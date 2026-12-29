# SPDX-License-Identifier: Apache-2.0
"""Recognize directly invoked, by-value closures returning async blocks."""
from lower import word


def block(nodes, i):
    if [n.text for n in nodes[i:i+5]] != ['move', '|', '|', 'async', 'move']:
        return None
    j = i + 5
    while word(nodes, j) in ('requires', 'ensures', 'canceled') and word(nodes, j+1) == '{':
        j += 2
    return j if word(nodes, j) == '{' else None


def invocation(nodes, i):
    if (word(nodes, i) != '(' or word(nodes, i+1) != '(' or nodes[i+1].kids
            or word(nodes, i+2) != '.' or word(nodes, i+3) != 'await'):
        return False
    body = nodes[i].kids
    return block(body, 0) == len(body) - 1
