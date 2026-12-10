"""Builds static/icons.svg: one small file holding only the icons the app uses.

To add an icon: add its Bootstrap Icons name (https://icons.getbootstrap.com)
to ICONS, run `python tools/build_icons.py`, and use `{{ icon('name') }}` in a
template. Commit the regenerated icons.svg. An icon Bootstrap doesn't have is
drawn in OWN_ICONS instead.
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
    'eye', 'fire', 'geo-alt', 'geo-alt-fill', 'grid-3x3', 'heart-fill', 'house', 'info-circle', 'list', 'pencil',
    'people', 'person', 'person-fill', 'play-circle', 'plus-lg', 'question-circle',
    'robot', 'search', 'star', 'star-fill', 'stars', 'stopwatch', 'wrench-adjustable', 'x-lg',
])

# Icons drawn here: name -> the shapes inside its 16x16 <symbol>
_LEAF = 'M8 1.314C12.438-3.248 23.534 4.735 8 15-7.534 4.736 3.562-3.248 8 1.314'  # heart-fill's outline
OWN_ICONS = {
    # Four leaves and a stem: the lucky bot mark
    'clover': ''.join(
        f'<path transform="rotate({angle} 8 6.8) translate(5.36 .05) scale(.33 .43)" d="{_LEAF}"/>'
        for angle in (45, 135, 225, 315)
    ) + '<path d="M7.55 7.6h.9c.1 2.6.9 4.9 2.6 7.2l-.8.6C8.5 13 7.6 10.6 7.55 7.6"/>',
}


def symbol(name):
    if name in OWN_ICONS:
        return f'<symbol id="{name}" viewBox="0 0 16 16">{OWN_ICONS[name]}</symbol>'
    response = requests.get(SOURCE.format(name=name), timeout=20)
    response.raise_for_status()
    svg = response.text
    body = re.search(r'<svg[^>]*>(.*)</svg>', svg, re.S).group(1)
    body = re.sub(r'>\s+<', '><', body.strip())
    return f'<symbol id="{name}" viewBox="0 0 16 16">{body}</symbol>'


def main():
    names = sorted(ICONS + list(OWN_ICONS))
    symbols = ''.join(symbol(name) for name in names)
    TARGET.write_text(f'<svg xmlns="http://www.w3.org/2000/svg">{symbols}</svg>\n')
    print(f'{len(names)} icons -> {TARGET} ({TARGET.stat().st_size} bytes)')


if __name__ == '__main__':
    main()
