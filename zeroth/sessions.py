"""Measure synthetic play sessions from roster assignments and event traces.

Reports only structural measurements and makes no inference about enjoyment.
"""
import re
from itertools import pairwise

_ID = re.compile(r'[A-Za-z0-9_-]{1,64}')
_RESERVED = frozenset({'start', 'input', 'retry', 'finish', 'quit'})
_FIELDS = frozenset({'id', 'project', 'build', 'scenario', 'kind',
                     'player', 'exposure'})
_GROUP = ('project', 'build', 'scenario', 'kind', 'exposure')
_KINDS = frozenset({'human', 'model', 'scripted'})
_EXPOSURES = frozenset({'fresh', 'returning', 'unknown'})


def _ident(value):
    """Raise ValueError unless value is an ASCII identifier of 1..64 chars."""
    if type(value) is not str or not _ID.fullmatch(value):
        raise ValueError('invalid identifier')


def _is_int(value):
    """Return True for exact int values, excluding bool."""
    return type(value) is int


def _measure(trace, marks, threshold):
    """Validate one trace and return (status, attempts, stalls, completion_ms)."""
    if type(trace) is not list:
        raise ValueError('trace must be a list')
    if not trace:
        return 'missing', 0, 0, None
    prev = start = terminal = anchor = None
    attempts = stalls = 0
    seen = set()
    for item in trace:
        if type(item) is not list or len(item) != 2:
            raise ValueError('event must be [elapsed_ms, event]')
        t, ev = item
        if not _is_int(t) or t < 0 or (prev is not None and t < prev):
            raise ValueError('elapsed_ms must be nonnegative nondecreasing')
        if type(ev) is not str:
            raise ValueError('event name must be a string')
        if terminal is not None:
            raise ValueError('event after terminal')
        prev = t
        if start is None:
            if ev != 'start':
                raise ValueError('trace must begin with start')
            start = anchor = t
            attempts = 1
            continue
        is_anchor = False
        if ev == 'start':
            raise ValueError('duplicate start')
        elif ev == 'retry':
            attempts += 1
            seen = set()
            is_anchor = True
        elif ev in ('finish', 'quit'):
            terminal = ev
            is_anchor = True
        elif ev in marks:
            if ev not in seen:
                seen.add(ev)
                is_anchor = True
        elif ev != 'input':
            raise ValueError('unknown event')
        if is_anchor:
            if t - anchor >= threshold:
                stalls += 1
            anchor = t
    if terminal is None:
        if prev - anchor >= threshold:
            stalls += 1
        return 'interrupted', attempts, stalls, None
    if terminal == 'quit':
        return 'abandoned', attempts, stalls, None
    return 'completed', attempts, stalls, prev - start


def report_export(packet, threshold_ms, *, include_timing=False):
    """Read a complete recorder export only when its timing and coverage are known."""
    if type(packet) is not dict or set(packet) != {'roster', 'traces', 'milestones', 'caveats'}:
        raise ValueError('invalid session export')
    if type(packet['caveats']) is not list or packet['caveats']:
        raise ValueError('session export needs reconciliation')
    return report(packet['roster'], packet['traces'], packet['milestones'], threshold_ms,
                  include_timing=include_timing)


def report(roster, traces, milestones, threshold_ms, *, include_timing=False):
    """Validate inputs and return per-session, per-group, and hold results."""
    if type(include_timing) is not bool:
        raise ValueError('include_timing must be a boolean')
    if type(roster) is not list or type(traces) is not dict:
        raise ValueError('roster must be a list and traces a dict')
    if type(milestones) is not list:
        raise ValueError('milestones must be a list')
    if not _is_int(threshold_ms) or threshold_ms <= 0:
        raise ValueError('threshold_ms must be a positive int')
    for m in milestones:
        _ident(m)
        if m in _RESERVED:
            raise ValueError('milestone uses reserved name')
    marks = frozenset(milestones)
    if len(marks) != len(milestones):
        raise ValueError('duplicate milestone')
    ids = set()
    for entry in roster:
        if type(entry) is not dict or set(entry) != _FIELDS:
            raise ValueError('roster entry must have exact keys')
        for key in _FIELDS:
            _ident(entry[key])
        if entry['kind'] not in _KINDS:
            raise ValueError('invalid kind')
        if entry['exposure'] not in _EXPOSURES:
            raise ValueError('invalid exposure')
        if entry['id'] in ids:
            raise ValueError('duplicate session assignment')
        ids.add(entry['id'])
    for key in traces:
        if key not in ids:
            raise ValueError('trace for unknown session id')
    sessions, groups, index = [], [], {}
    confirmed = set()
    hold = not roster
    for entry in roster:
        trace = traces.get(entry['id'], [])
        status, attempts, stalls, comp = _measure(trace, marks, threshold_ms)
        who = (entry['project'], entry['player'])
        if who in confirmed and entry['exposure'] != 'returning':
            raise ValueError('exposure must be returning after prior start')
        if status != 'missing':
            confirmed.add(who)
        if status in ('missing', 'interrupted'):
            hold = True
        sessions.append({'id': entry['id'], 'status': status,
                         'attempts': attempts, 'stalls': stalls,
                         'completion_ms': comp})
        if include_timing:
            sessions[-1]['elapsed_ms'] = trace[-1][0] - trace[0][0] if trace else None
            sessions[-1]['longest_gap_ms'] = max(
                (b[0] - a[0] for a, b in pairwise(trace)), default=None)
        gkey = tuple(entry[k] for k in _GROUP)
        if gkey not in index:
            group = {k: entry[k] for k in _GROUP}
            group.update(assigned=0, completed=0, abandoned=0,
                         interrupted=0, missing=0, completion_ms=[])
            index[gkey] = group
            groups.append(group)
        group = index[gkey]
        group['assigned'] += 1
        group[status] += 1
        if status == 'completed':
            group['completion_ms'].append(comp)
    return {'sessions': sessions, 'groups': groups, 'hold': hold}
