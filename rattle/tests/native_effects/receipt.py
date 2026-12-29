#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Summarize a completed clean-source check-project.sh run. Requires original logs."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re


def summarize(folder):
    def read(file):
        return (folder/file).read_text()

    revision = read('revision').strip()
    if not re.fullmatch('[0-9a-f]{40}', revision) or read('complete') != read('revision'):
        raise ValueError('missing or inconsistent completion marker')
    snapshot = read('start')
    if snapshot != read('end'):
        raise ValueError('changed snapshot')
    clean, *tools = snapshot.splitlines()
    if clean != sha256(b'').hexdigest() + '  -':
        raise ValueError('dirty source tree')
    hashes = {}
    for index, line in enumerate(tools):
        digest, name = line.split('  ', 1)
        if not re.fullmatch('[0-9a-f]{64}', digest):
            raise ValueError('invalid tool digest')
        hashes['correspondence' if index == 3 else Path(name).name] = digest
    suites = read('passed').splitlines()
    expected = {'effects', 'antt', 'requests'}
    if 'correspondence' in suites:
        expected.add('correspondence')
    if set(hashes) != expected or len(tools) != len(expected):
        raise ValueError('unexpected compiler inputs')
    if len(set(suites)) != len(suites) or not suites:
        raise ValueError('missing or duplicated suites')
    checks = {}
    for suite, command in zip(suites, read('commands').splitlines(), strict=True):
        if not re.fullmatch('[a-z_]+', suite):
            raise ValueError('invalid suite name')
        log = (folder/(suite+'.log')).read_bytes()
        checks[suite] = dict(command=command.strip(), log_sha256=sha256(log).hexdigest())
        if suite in {'admissions', 'rewrites', 'economy', 'permissions', 'steady'}:
            data = (folder/(suite+'.json')).read_bytes()
            report = json.loads(data)
            if report.get('compiler_sha256') != hashes['effects']:
                raise ValueError(f'{suite}: mismatched compiler')
            if suite in {'admissions', 'rewrites', 'economy'} and report.get('complete') is not True:
                raise ValueError(f'{suite}: incomplete report')
            checks[suite]['report_sha256'] = sha256(data).hexdigest()
    return dict(revision=revision, clean_sources=True, prebuilt_inputs=True,
                tool_sha256=hashes, passed=suites, checks=checks)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    print(json.dumps(summarize(parser.parse_args().folder), indent=2))
