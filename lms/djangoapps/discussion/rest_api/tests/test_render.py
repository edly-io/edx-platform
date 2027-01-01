"""
Tests for content rendering
"""


import re
import time

import ddt
from bs4 import BeautifulSoup
from django.test import SimpleTestCase, TestCase
from django.utils.safestring import SafeString

from lms.djangoapps.discussion.rest_api.render import render_body, render_email_body


def _add_p_tags(raw_body):
    """Return raw_body surrounded by p tags"""
    return f"<p>{raw_body}</p>"


@ddt.ddt
class RenderBodyTest(TestCase):
    """Tests for render_body"""

    def test_empty(self):
        assert render_body('') == ''

    @ddt.data(
        ("*", "em"),
        ("**", "strong"),
        ("`", "code"),
    )
    @ddt.unpack
    def test_markdown_inline(self, delimiter, tag):
        assert render_body(f'{delimiter}some text{delimiter}') == f'<p><{tag}>some text</{tag}></p>'

    @ddt.data(
        "b", "blockquote", "code", "del", "dd", "dl", "dt", "em", "h1", "h2", "h3", "i", "kbd",
        "li", "ol", "p", "pre", "s", "sup", "sub", "strong", "strike", "ul"
    )
    def test_openclose_tag(self, tag):
        raw_body = f"<{tag}>some text</{tag}>"
        is_inline_tag = tag in ["b", "code", "del", "em", "i", "kbd", "s", "sup", "sub", "strong", "strike"]
        rendered_body = _add_p_tags(raw_body) if is_inline_tag else raw_body
        assert render_body(raw_body) == rendered_body

    @ddt.data("br", "hr")
    def test_selfclosing_tag(self, tag):
        raw_body = f"<{tag}>"
        is_inline_tag = tag == "br"
        rendered_body = _add_p_tags(raw_body) if is_inline_tag else raw_body
        assert render_body(raw_body) == rendered_body

    @ddt.data(
        ("http", True),
        ("https", True),
        ("ftp", True),
        ("gopher", False),
        ("file", False),
        ("data", False),
    )
    @ddt.unpack
    def test_protocols_a_tag(self, protocol, is_allowed):
        raw_body = f'<a href="{protocol}://foo" title="bar">baz</a>'
        cleaned_body = '<a title="bar">baz</a>'
        rendered = render_body(raw_body)
        if is_allowed:
            assert rendered == _add_p_tags(raw_body)
        else:
            assert rendered == _add_p_tags(cleaned_body)

    @ddt.data(
        ("http", True),
        ("https", True),
        ("gopher", False),
        ("file", False),
        ("data", False),
    )
    @ddt.unpack
    def test_protocols_img_tag(self, protocol, is_allowed):
        raw_body = f'<img alt="bar" height="222" src="{protocol}://foo" title="baz" width="111">'
        cleaned_body = '<img alt="bar" height="222" title="baz" width="111">'
        rendered = render_body(raw_body)
        if is_allowed:
            assert rendered == _add_p_tags(raw_body)
        else:
            assert rendered == _add_p_tags(cleaned_body)

    def test_script_tag(self):
        raw_body = '<script type="text/javascript">alert("evil script");</script>'
        assert render_body(raw_body) == ''

    @ddt.data(
        ("br", '<p>foo<br>bar</p>'),  # br is allowed inside p
        ("li", '<p>foo</p><li>bar<p></p></li>'),  # unpaired li only allowed if followed by another li
        ("hr", '<p>foo</p><hr>bar<p></p>'),  # hr is not allowed inside p
        ("img", '<p>foo<img>bar</p>'),  # unpaired img allowed, empty img doesn't render
        ("i", '<p>foo<i>bar</i></p>'),
    )
    @ddt.unpack
    def test_unpaired_tags(self, tag, rendered_output):
        raw_body = f"foo<{tag}>bar"
        assert render_body(raw_body) == rendered_output

    def test_interleaved_tags(self):
        self.assertHTMLEqual(
            render_body('foo<i>bar<b>baz</i>quux</b>greg'),
            '<p>foo<i>bar<b>baz</b></i><b>quux</b>greg</p>',
        )


def _render(raw_body, body_text=''):
    return render_email_body(raw_body, body_text)


@ddt.ddt
class RenderEmailBodyTest(SimpleTestCase):
    """Tests for render_email_body"""

    @ddt.data(
        ('<p><strong>bold</strong> and <em>it</em></p>', '<p><strong>bold</strong> and <em>it</em></p>'),
        ('**bold** and *it*', '**bold** and *it*'),
        ('<p><b>b</b><i>i</i><u>u</u><br>x</p>', '<p><b>b</b><i>i</i><u>u</u><br>x</p>'),
        ('<ul><li>a</li></ul><ol><li>b</li></ol>', '<ul><li>a</li></ul><ol><li>b</li></ol>'),
        ('<blockquote><p>q</p></blockquote>', '<blockquote><p>q</p></blockquote>'),
        ('<pre><code>x = 1</code></pre>', '<pre><code>x = 1</code></pre>'),
        ('', ''),
        (None, ''),
    )
    @ddt.unpack
    def test_formatting_preserved(self, raw_body, expected):
        output = _render(raw_body)
        assert output == expected
        assert isinstance(output, SafeString)

    @ddt.data(
        '<script>alert(1)</script>ok',
        '<style>p{color:red}</style>ok',
        '<svg><script>alert(1)</script></svg>',
        '<math><style>p{color:red}</style></math>',
    )
    def test_script_and_style_removed_with_content(self, raw_body):
        output = _render(raw_body)
        for unwanted in ('<script', '<style', 'alert', 'color:red'):
            assert unwanted not in output

    def test_nested_script_is_inert(self):
        output = _render('<scr<script>ipt>alert(1)</script>')
        assert '<script' not in output
        assert '<scr' not in output
        assert {tag.name for tag in BeautifulSoup(output, 'html.parser').find_all(True)} <= {'p'}

    @ddt.data(
        ('<p onclick="alert(1)" style="color:red" class="c" id="i">t</p>', '<p>t</p>'),
        ('<b onmouseover=alert(1)>t</b>', '<b>t</b>'),
        ('<p title=x lang=y dir=rtl>t</p>', '<p>t</p>'),
    )
    @ddt.unpack
    def test_attributes_dropped(self, raw_body, expected):
        assert _render(raw_body) == expected

    @ddt.data(
        '<img src=x onerror=alert(1)>',
        '<iframe src="https://e"></iframe>',
        '<form action="https://e"><input name=p></form>',
        '<table><tr><td>t</td></tr></table>',
    )
    def test_disallowed_tags_unwrapped(self, raw_body):
        output = _render(raw_body)
        for unwanted in ('<img', 'onerror', '<iframe', '<form', '<input', '<table'):
            assert unwanted not in output
        if '<td>' in raw_body:
            assert 't' in output

    @ddt.data(
        '<a href="javascript:alert(1)">x</a>',
        '<a href="JaVaScRiPt:alert(1)">x</a>',
        '<a href=" javascript:alert(1)">x</a>',
        '<a href="jav&#x09;ascript:alert(1)">x</a>',
        '<a href="data:text/html;base64,PHNjcmlwdD4=">x</a>',
        '<a href="vbscript:x">x</a>',
        '<a href="//evil.example/p">x</a>',
        '<a href="/relative">x</a>',
        '<a href="https://[x">x</a>',
        '<a href="//[x">x</a>',
        '<a href="https://bank.example\uff03@evil.example">x</a>',
        '<a href="https://evil.example/\u202egpj.exe">x</a>',
        '<a href="https://evil.example/\u2066gpj.exe">x</a>',
        '<a href="https://evil.example/\u200bgpj.exe">x</a>',
        '<a href="mailto:a@b">x</a>',
        '<a href="https://bank.example@evil.example/">x</a>',
        '<a href="https://evil.example%2F@bank.example">x</a>',
        '<a href="https://@evil.example/">x</a>',
        '<a href="tel:+100">x</a>',
        '<a href="https:evil.example">x</a>',
        '<a href="https:\\\\evil.example">x</a>',
        "<a href='\x01javascript:alert(1)'>x</a>",
    )
    def test_dangerous_hrefs_dropped(self, raw_body):
        output = _render(raw_body)
        assert 'href' not in output
        assert 'x' in output

    def test_spoofed_link_shows_real_url(self):
        output = _render('<a href="https://evil.example/login">https://bank.example</a>')
        assert 'href="https://evil.example/login"' in output
        assert '</a> (https://evil.example/login)' in output

    def test_matching_url_not_duplicated(self):
        output = _render('<a href="https://x.example/">https://x.example/</a>')
        assert '(https://x.example/)' not in output

    def test_empty_link_made_visible(self):
        assert '(https://x.example/)' in _render('<a href="https://x.example/"></a>')

    def test_url_text_cannot_inject(self):
        output = _render('<a href="https://e.example/?q=&quot;&gt;&lt;script&gt;">t</a>')
        assert '<script' not in output
        hrefs = re.findall(r'href="([^"]*)"', output)
        assert hrefs
        for href in hrefs:
            assert '<' not in href
            assert '>' not in href

    def test_markdown_image_stays_literal(self):
        output = _render('![a](https://t.example/p.gif)')
        assert output == '![a](https://t.example/p.gif)'
        assert '<img' not in output

    def test_unclickable_url_text(self):
        assert 'href' not in _render('<a href="javascript:x">https://bank.example</a>')

    def test_bare_url_stays_text(self):
        assert _render('<p>https://x.example</p>') == '<p>https://x.example</p>'

    def test_link_text_with_markup(self):
        output = _render('<a href=https://e.example><b>https://e.example</b></a>')
        assert '<b>https://e.example</b>' in output
        assert '(https://e.example)' not in output

    def test_annotated_url_percent_encoded(self):
        output = _render('<a href="https://e.example/\u00fc">t</a>')
        assert '(https://e.example/%C3%BC)' in output

    def _timed_render(self, label, body, body_text=''):
        """Render body, asserting it takes under 1 second."""
        start = time.monotonic()
        output = _render(body, body_text)
        elapsed = time.monotonic() - start
        print(f'render_email_body {label}: {elapsed:.3f}s')
        assert elapsed < 1
        return output

    def test_body_at_length_cap_keeps_formatting(self):
        link = '<a href="https://e.example/' + 'a' * 5_000 + '">t</a>'
        body = (link + '<p>word <b>x</b></p>' * 1_000)[:20_000]
        assert len(body) == 20_000
        assert '<b>x</b>' in self._timed_render('20000 chars', body)

    def test_body_over_length_cap_is_plain_text(self):
        body = '<p>word <b>x</b></p>' * 50_000
        output = self._timed_render('1 MB', body, BeautifulSoup(body, 'html.parser').get_text())
        assert output.startswith('<p>word x')
        assert output.count('<') == 2

    @ddt.data(
        '[', '`', '<b>', '<div>', '<blockquote>', '<ul><li>', '<a href="https://e.example">t</a>', '<a ', '<', '&',
    )
    def test_hostile_input_is_fast(self, unit):
        for length in (5_000, 20_000):
            self._timed_render(f'{length} of {unit}', unit * (length // len(unit)))
        self._timed_render(f'1 MB of {unit}', unit * (1_000_000 // len(unit)), 'text')

    def test_supplied_plain_text_is_escaped(self):
        assert _render('x' * 20_001, '<b>x</b>') == '<p>&lt;b&gt;x&lt;/b&gt;</p>'

    @ddt.data(
        '\u202a', '\u202b', '\u202c', '\u202d', '\u202e', '\u2066', '\u2067', '\u2068', '\u2069',
        '&#x202e;', '&#8294;',
    )
    def test_bidi_controls_removed(self, control):
        output = _render(f'<a href="https://evil.example/">x{control}</a>')
        assert output == (
            '<a href="https://evil.example/" rel="noopener noreferrer">x</a> (https://evil.example/)'
        )

    def test_bidi_controls_removed_from_over_long_body(self):
        assert _render('x' * 20_001, 'a\u202eb') == '<p>ab</p>'

    def test_title_and_lang_dropped_from_links(self):
        output = _render('<a href="https://e.example/" title="y" lang="z">https://e.example/</a>')
        assert output == '<a href="https://e.example/" rel="noopener noreferrer">https://e.example/</a>'

    def test_entities(self):
        output = _render('<p>Hi&nbsp;there &amp; &lt;b&gt;x&lt;/b&gt;</p>')
        assert '&amp;' in output
        assert '&lt;b&gt;' in output
        for unwanted in ('<b>', '&amp;amp;', '&amp;nbsp;'):
            assert unwanted not in output
        assert '&nbsp;' in output or '\xa0' in output

    def test_comments_stripped(self):
        assert '<!--' not in _render('<!-- c -->ok')
