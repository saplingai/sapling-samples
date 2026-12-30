"""Match one saved sapling bulk-detect plan job without exporting its contents."""

from contextlib import contextmanager
import json
import os
import re
import stat
from typing import NamedTuple
from uuid import UUID

from check_documents import Stopped


class PlannedJob(NamedTuple):
    position: dict
    total_chars: int
    ids: list


def check(condition):
    if not condition:
        raise Stopped('Check the original manifest, job number and selected JSONL. '
                      'Each row needs a unique ID. No queue was written.')


@contextmanager
def directory(path):
    # Anchor both reads to the same directory and refuse symlinks at every step.
    check(os.name == 'posix' and path.name == 'manifest.json'
          and path.anchor in ('', '/') and '..' not in path.parts)
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open(path.anchor or '.', flags)
    try:
        for part in path.parent.parts:
            if part != path.anchor:
                child = os.open(part, flags, dir_fd=fd)
                os.close(fd)
                fd = child
        yield fd
    finally:
        os.close(fd)


def read_file(fd, name, limit):
    def opener(filename, flags):
        return os.open(filename, flags | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)

    with open(name, 'rb', opener=opener) as stream:
        info = os.fstat(stream.fileno())
        check(stat.S_ISREG(info.st_mode) and info.st_size <= limit)
        content = stream.read(limit + 1)
        check(len(content) == info.st_size)
        return content.decode('utf-8')


def unique_keys(pairs):
    obj = dict(pairs)
    check(len(obj) == len(pairs))
    return obj


def select_job(plan, number):
    check(isinstance(plan, dict) and plan.keys() == {'total_jobs', 'total_items', 'total_chars', 'jobs'})
    jobs = plan['jobs']
    check(isinstance(jobs, list) and 1 <= number <= len(jobs) <= 10_000)
    check(all(type(plan[k]) is int for k in ('total_jobs', 'total_items', 'total_chars')))
    count = size = 0
    keys = set()
    for i, job in enumerate(jobs, 1):
        check(isinstance(job, dict) and job.keys() == {
            'file', 'start_index', 'total_items', 'total_chars', 'idempotency_key'})
        check(job['file'] == f'job-{i:06d}.jsonl')
        check(type(job['start_index']) is int and job['start_index'] == count)
        items, chars = job['total_items'], job['total_chars']
        check(type(items) is int and 1 <= items <= 1000)
        check(type(chars) is int and items <= chars <= min(1_000_000, items * 200_000))
        key = job['idempotency_key']
        check(isinstance(key, str) and str(UUID(key, version=4)) == key and key not in keys)
        keys.add(key)
        count += items
        size += chars
    check((len(jobs), count, size) == (plan['total_jobs'], plan['total_items'], plan['total_chars']))
    return jobs[number - 1]


def load_job(path, number):
    check(number and re.fullmatch('[1-9][0-9]{0,4}', number))
    number = int(number)
    try:
        with directory(path) as fd:
            plan = json.loads(read_file(fd, 'manifest.json', 4_000_000), object_pairs_hook=unique_keys)
            job = select_job(plan, number)
            content = read_file(fd, f'job-{number:06d}.jsonl', 8_000_000)
        # Split only on LF. A Unicode line separator can be part of a valid string.
        lines = content.removesuffix('\n').split('\n', 1000)
        check(len(lines) == job['total_items'])
        ids = []
        size = 0
        for line in lines:
            row = json.loads(line, object_pairs_hook=unique_keys)
            check(isinstance(row, dict) and row.keys() == {'id', 'text'})
            identity, text = row['id'], row['text']
            check(isinstance(identity, str) and 1 <= len(identity) <= 128 and identity.strip())
            check(isinstance(text, str) and 1 <= len(text) <= 200_000
                  and re.search(r'[^\s\u200b\u2060\ufeff\u00ad]', text))
            # The planner excludes NULs and lone surrogates, so API cleaning preserves length.
            check(not re.search(r'[\x00\ud800-\udfff]', text + identity))
            ids.append(identity)
            size += len(text)
        check(len(set(ids)) == len(ids) and size == job['total_chars'])
        return PlannedJob({'job_number': number, 'start_index': job['start_index']}, size, ids)
    except (OSError, ValueError, RecursionError):
        raise Stopped('Cannot read the saved plan. Check the original private files and paths.') from None
