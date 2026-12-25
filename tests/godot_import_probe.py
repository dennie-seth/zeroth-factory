"""Manual Linux fixture for observing texture imports. No customer project needed."""
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile


ENGINE = Path("/usr/local/bin/godot")
ENGINE_PIN = "32f8d7596c4b41185512b1c49d69f2da3be018fd784a53e349fa92a98a97bcde"
HEADER = "89504e470d0a1a0a0000000d49484452000000030000000208060000009d74661a"
END = "0000000049454e44ae426082"
SOURCE = bytes.fromhex(HEADER + "0000001449444154789c63f8cfc0f01f0c19feff4746ff01aa6f0ef2c990f193" + END)
OTHER = bytes.fromhex(HEADER + "0000001749444154789c63f8cfc0f01f0c19feff07232001660100aa6f0ef2d1f5f4a3" + END)
PROJECT = 'config_version=5\n[application]\nconfig/name="Texture probe"\n'
PROBE = """extends SceneTree
func _initialize():
    var texture = ResourceLoader.load("res://sample.png", "Texture2D")
    if not texture is Texture2D:
        quit(2)
        return
    var image = texture.get_image()
    if image == null or image.is_empty():
        quit(3)
        return
    var pixels = []
    for y in range(image.get_height()):
        for x in range(image.get_width()):
            pixels.append(image.get_pixel(x, y).to_html(true))
    print("OBS ", JSON.stringify({"type": texture.get_class(), "path": texture.resource_path,
        "size": [texture.get_width(), texture.get_height()], "pixels": pixels}))
    quit(0)
"""


def digest(data):
    return hashlib.sha256(data).hexdigest()


def invoke(folder, *args):
    env = dict(HOME=str(folder.parent), PATH="/usr/bin:/bin", LANG="C.UTF-8")
    proc = subprocess.run([ENGINE, "--headless", *args], cwd=folder, env=env,
                          capture_output=True, text=True, timeout=45)
    print(json.dumps(dict(args=args, code=proc.returncode, out=proc.stdout, err=proc.stderr)),
          flush=True)
    proc.check_returncode()


def prepare(root, name, data):
    folder = root / name / "project"
    folder.mkdir(parents=True)
    (folder / "project.godot").write_text(PROJECT)
    (folder / "probe.gd").write_text(PROBE)
    (folder / "sample.png").write_bytes(data)
    invoke(folder, "--import")
    artifact, = (folder / ".godot/imported").glob("sample.png-*.ctex")
    return folder, artifact


def observe(label, folder, artifact):
    print(json.dumps(dict(label=label, source=digest((folder / "sample.png").read_bytes()),
                          metadata=digest((folder / "sample.png.import").read_bytes()),
                          artifact=digest(artifact.read_bytes()))), flush=True)
    invoke(folder, "--script", "res://probe.gd")


def main():
    if digest(ENGINE.read_bytes()) != ENGINE_PIN:
        raise RuntimeError("Unexpected Godot build")
    print(json.dumps(dict(engine=ENGINE_PIN, script=digest(PROBE.encode()),
                          project=digest(PROJECT.encode()))), flush=True)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        folder, artifact = prepare(root, "first", SOURCE)
        observe("clean", folder, artifact)
        second, other = prepare(root, "second", OTHER)
        observe("alternate", second, other)
        original = artifact.read_bytes()
        # Replace only the generated texture in this disposable fixture.
        artifact.write_bytes(other.read_bytes())
        observe("swapped", folder, artifact)
        artifact.write_bytes(original)
        observe("restored", folder, artifact)


if __name__ == "__main__":
    main()
