"""Builds static/icons.svg: one small file holding only the icons the app uses.

To add an icon: add its Bootstrap Icons name (https://icons.getbootstrap.com)
to ICONS, run `python tools/build_icons.py`, and use `{{ icon('name') }}` in a
template. Commit the regenerated icons.svg.
"""
import re
from pathlib import Path

import requests

VERSION = '1.11.2'
SOURCE = f'https://cdn.jsdelivr.net/npm/bootstrap-icons@{VERSION}/icons/{{name}}.svg'
TARGET = Path(__file__).parent.parent / 'static' / 'icons.svg'

ICONS = sorted([
    'arrow-down-up', 'arrow-left', 'arrow-right', 'bar-chart-line', 'binoculars',
    'box-arrow-right', 'box-arrow-up-right', 'calendar-event', 'calendar-x', 'calendar3',
    'chat-left-text', 'check-circle', 'check-lg', 'chevron-right', 'circle-fill',
    'clipboard-data', 'clipboard-x', 'cloud-check', 'cloud-download', 'cloud-slash',
    'cloud-upload', 'controller', 'exclamation-triangle', 'exclamation-triangle-fill',
    'eye', 'geo-alt', 'geo-alt-fill', 'grid-3x3', 'house', 'info-circle', 'list', 'pencil',
    'people', 'person', 'person-fill', 'play-circle', 'plus-lg', 'question-circle',
    'robot', 'search', 'stars', 'stopwatch', 'wrench-adjustable', 'x-lg',
])


def symbol(name):
    response = requests.get(SOURCE.format(name=name), timeout=20)
    response.raise_for_status()
    svg = response.text
    body = re.search(r'<svg[^>]*>(.*)</svg>', svg, re.S).group(1)
    body = re.sub(r'>\s+<', '><', body.strip())
    return f'<symbol id="{name}" viewBox="0 0 16 16">{body}</symbol>'


def main():
    symbols = ''.join(symbol(name) for name in ICONS)
    TARGET.write_text(f'<svg xmlns="http://www.w3.org/2000/svg">{symbols}</svg>\n')
    print(f'{len(ICONS)} icons -> {TARGET} ({TARGET.stat().st_size} bytes)')


if __name__ == '__main__':
    main()
