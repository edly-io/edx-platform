"""
Content rendering functionality

Note that this module is designed to imitate the front end behavior as
implemented in Markdown.Sanitizer.js.
"""
import unicodedata
from urllib.parse import urlsplit

import nh3
import markdown
from bs4 import BeautifulSoup
from django.utils.encoding import iri_to_uri
from django.utils.html import format_html
from django.utils.safestring import mark_safe

ALLOWED_TAGS = nh3.ALLOWED_TAGS | {
    'br', 'dd', 'del', 'dl', 'dt', 'h1', 'h2', 'h3', 'h4', 'hr', 'img', 'kbd', 'p', 'pre', 's',
    'strike', 'sub', 'sup', 'table', 'thead', 'th', 'tbody', 'tr', 'td', 'tfoot'
}
ALLOWED_ATTRIBUTES = {
    "a": {"href", "title", "target", "rel"},
    "img": {"src", "alt", "title", "width", "height"},
}


def render_body(raw_body):
    """
    Render raw_body to HTML.

    This includes the following steps:

    * Convert Markdown to HTML
    * Sanitise HTML using nh3

    Note that this does not prevent Markdown syntax inside a MathJax block from
    being processed, which the forums JavaScript code does.
    """
    rendered_html = markdown.markdown(raw_body)
    sanitised_html = nh3.clean(
        rendered_html,
        tags=ALLOWED_TAGS,
        attributes=ALLOWED_ATTRIBUTES,
        link_rel=None,
    )
    return sanitised_html


EMAIL_ALLOWED_TAGS = {
    'a', 'b', 'blockquote', 'br', 'code', 'em', 'i', 'li', 'ol', 'p', 'pre', 'strong', 'u', 'ul',
}
EMAIL_ALLOWED_ATTRIBUTES = {'*': set(), 'a': {'href'}}
# Sanitiser time grows steeply with deeply nested input.
EMAIL_BODY_MAX_LENGTH = 20_000
# Bidi embeddings, overrides and isolates can visually reverse the URL shown after a link.
BIDI_CONTROLS = dict.fromkeys([*range(0x202A, 0x202F), *range(0x2066, 0x206A)])


def _absolute_http_links_only(element, attribute, value):  # pylint: disable=unused-argument
    """nh3 attribute_filter: keep only absolute http(s) hrefs without hidden characters."""
    if attribute != 'href':
        return value
    # nh3 keeps the original attribute if this callback raises, so every error must drop it.
    try:
        href = value.strip()
        if any(unicodedata.category(char) in ('Cc', 'Cf') for char in href):
            return None
        url = urlsplit(href)
        if url.scheme.lower() not in ('http', 'https') or not url.hostname:
            return None
        if url.username is not None or url.password is not None:
            return None
        return iri_to_uri(href)
    except Exception:  # pylint: disable=broad-except
        return None


def _clean_email_html(html):
    return nh3.clean(
        html,
        tags=EMAIL_ALLOWED_TAGS,
        attributes=EMAIL_ALLOWED_ATTRIBUTES,
        url_schemes={'http', 'https'},
        attribute_filter=_absolute_http_links_only,
    )


def render_email_body(raw_body, body_text):
    """
    Render a forum post body as sanitised HTML for notification emails.

    Links stay clickable, but their real URL is shown after the link text so a
    disguised link is visible. Over-long bodies are returned as body_text, escaped.
    """
    raw_body = raw_body or ''
    if len(raw_body) > EMAIL_BODY_MAX_LENGTH:
        return format_html('<p>{}</p>', (body_text or '').translate(BIDI_CONTROLS))
    # Stripped after cleaning so that entity-encoded controls are caught too.
    soup = BeautifulSoup(_clean_email_html(raw_body).translate(BIDI_CONTROLS), 'html.parser')
    for link in soup.find_all('a', href=True):
        if link.get_text(strip=True) != link['href']:
            link.insert_after(f" ({link['href']})")
    # Sanitise again so the sanitiser is always the last step.
    return mark_safe(_clean_email_html(str(soup)))
