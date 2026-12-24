"""Bounded, owner-initiated website navigation and public site search."""
from dataclasses import dataclass
import os
import re
from urllib.parse import urlsplit

from cloud.web_reader import public_addresses, public_url
from cloud.web_research import private_query


SITES = {
    'apple support': 'support.apple.com',
    'github docs': 'docs.github.com',
    'microsoft learn': 'learn.microsoft.com',
    'python docs': 'docs.python.org',
    'wikipedia': 'en.wikipedia.org',
}
COMMAND = re.compile(r'^(?:(?:hey\s+)?(?:lya|liya|laya)[,\s]+)?(?:please\s+)?(?:open|go to|visit)\s+(.+)$', re.I)
SEARCH = re.compile(r'(?:\s*,\s*|\s+)(?:(?:and(?: then)?|then|to)\s+)?'
                    r'(?:search(?: (?:it|the site))?(?: for)?|look up|find)\b\s*(.*)$', re.I)
REPORT = re.compile(r'[,\s]+(?:and(?: then)?|then)\s+(?:tell me(?: .*)?|summarize(?: .*)?)$', re.I)
UNSUPPORTED = re.compile(r'\b(?:and(?: then)?|then)\s+(?:sign in|log in|submit|send|buy|pay|download|delete|upload)\b', re.I)
ON_LAPTOP = re.compile(r'\s+(?:on|in) (?:my|the) (?:laptop|pc|computer)(?=$|[\s,.!?])', re.I)  # "Open youtube.com on my laptop."
SECRET = re.compile(r'\b(?:password|passphrase|secret|api[ _-]?key|token)\s*(?:is\s+|[:=])|'
                    r'\b(?:sk-|nvapi-|ghp_|github_pat_)\S+|[\w.+-]+@[\w.-]+\.[a-z]{2,}', re.I)


@dataclass(frozen=True)
class WebsiteAction:
    address: str
    query: str | None = None


def parse(text: str) -> WebsiteAction | None:
    match = COMMAND.fullmatch(text.strip())
    if not match:
        return None
    target = re.sub(r'^(?:the\s+)?(?:website|site)\s+', '', match[1], flags=re.I)
    if target.casefold() in ('this website', 'that website', 'this site', 'that site', 'the website', 'the site'):
        return WebsiteAction('')
    search = SEARCH.search(target)
    if search:
        return WebsiteAction(target[:search.start()].strip(' ,'), REPORT.sub('', search[1]).strip(' .!?'))
    if target.casefold().rstrip('.!?') in SITES or re.fullmatch(r'(?:https?://\S+|[\w-]+(?:\.[\w-]+)+\.?[!?]?)', target):
        return WebsiteAction(target.rstrip('.!?'))
    here = ON_LAPTOP.sub('', text)
    return parse(here) if here != text else None


def _address(value):
    if value.casefold() in ('this website', 'that website', 'this site', 'that site', 'the website', 'the site'):
        raise ValueError('Which website should I open? Say its name or give me the full address.')
    value = SITES.get(value.casefold(), value)
    if not re.fullmatch(r'(?:https://)?(?:[a-z0-9-]+\.)+[a-z]{2,63}(?:/[\w.~%/+-]*)?', value, re.I):
        raise ValueError('Give a public HTTPS website address, such as docs.python.org.')
    url = public_url(value if '://' in value else 'https://' + value)
    host = urlsplit(url).hostname
    if host.endswith(('.ts.net', '.home.arpa')):
        raise ValueError('This website command only searches public websites. Give a public address.')
    return url, host


def open_in_windows(url: str) -> bool:
    start = getattr(os, 'startfile', None)
    if start is None:
        return False
    start(url)
    return True


def run(action, *, opener, researcher, check):
    """Open only an explicit destination or a page read from its exact hostname."""
    if not action.address:
        return 'Which website should I open? Say its name or give me the full address.'
    try:
        address, host = _address(action.address)
    except ValueError as exc:
        return str(exc)
    query = action.query
    if query == '':
        return 'What should I search for on that website?'
    if query and (private_query(query) or SECRET.search(query) or '://' in query or UNSUPPORTED.search(query)):
        return 'Give me just the public topic to search for. This command opens and reads pages.'
    if query and len(query) > 240:
        return 'Give me a shorter public search topic, up to 240 characters.'
    check()
    try:
        public_addresses(host)
    except (OSError, ValueError):
        return f'I could not verify that {host} has a public address. Check the spelling and your connection.'
    check()

    def open_page(url):
        check()
        try:
            accepted = opener(url)
        except ValueError as exc:
            return str(exc)
        except OSError:
            accepted = False
        return ('Windows accepted the request to open the page.' if accepted else
                'Windows could not open the page. Check your default browser.')

    if not query:
        return open_page(address) + '\n' + address
    if researcher is None:
        return open_page(address) + '\nPublic web search is disabled on this laptop. Enable LYA’s existing public research connection to search the site.'
    try:
        report = researcher.investigate(query, mode='smart', max_sources=2, max_bytes=4000,
                                        timeout=14, check=check, site=host)
    except InterruptedError:
        raise
    except (OSError, ValueError):
        return open_page(address) + f'\nI could not verify a result on {host}. Check the topic or try a more specific search.'
    read = {source['id'] for source in report.source_status if source['kind'] == 'page_excerpt'}
    for row in report.records:
        if row['id'] not in read:
            continue
        try:
            result, actual_host = _address(row['url'])
        except ValueError:
            continue
        if actual_host != host:
            continue
        return open_page(result) + f"\n\nI read this passage on {host}:\n{row['excerpt']}\n\nSource: {result}"
    return open_page(address) + f'\nI found no readable page on {host} that I could verify.'
