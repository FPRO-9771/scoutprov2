from markdown_it import MarkdownIt
from markupsafe import Markup

# 'js-default' leaves raw HTML disabled, so user-entered text is escaped
# rather than passed through. It includes tables.
_md = MarkdownIt('js-default')


def render_markdown(text):
    """Render markdown text to safe HTML for use in templates."""
    return Markup(_md.render(text or ''))
