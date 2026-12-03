"""Compare song identities while retaining recording-version distinctions."""
import re
import unicodedata
from .chinese import simplified


def text_key(value):
    return ''.join(ch for ch in simplified(unicodedata.normalize('NFKC', value)).casefold() if ch.isalnum())


def singer_matches(wanted, actual):
    if not wanted:
        return True
    if not actual:
        return False
    if text_key(wanted) == text_key(actual):
        return True
    def names(value):
        # Chinese duet metadata may use spaces; English names retain theirs.
        value = re.sub(r'(?<=[\u3400-\u9fff])\s+(?=[\u3400-\u9fff])', '/', value)
        return {text_key(part) for part in re.split(r'[/、&,，;；_]+', value) if text_key(part)}
    wanted = re.sub(r'^(?:[A-Za-z]\.){2,}[A-Za-z]?\.?(?=[\u3400-\u9fff])', '', wanted)
    actual = re.sub(r'^(?:[A-Za-z]\.){2,}[A-Za-z]?\.?(?=[\u3400-\u9fff])', '', actual)
    target, native = names(wanted), names(actual)
    return bool(target) and target <= native


def version_tags(title):
    value = simplified(unicodedata.normalize('NFKC', title)).casefold().replace('_', '.')
    tags = set()
    for tag, pattern in (('dj', r'\bdj|dj版'), ('live', r'\blive\b|现场|演唱会'),
                         ('cover', r'\bcover\b|翻自|翻唱'), ('remix', r'\bremix\b|混音'),
                         ('excerpt', r'片段|节选|剪辑|\bexcerpt\b'), ('instrumental', r'伴奏|纯音乐|\binstrumental\b')):
        if re.search(pattern, value):
            tags.add(tag)
    tags.update('speed:' + speed for speed in re.findall(r'(\d+(?:\.\d+)?)\s*x\b', value))
    return frozenset(tags)


def title_matches(wanted, actual):
    if text_key(wanted) == text_key(actual):
        return True
    if version_tags(wanted) != version_tags(actual):
        return False
    # Bracketed film titles/translations are presentation metadata, while
    # DJ/Live/cover/speed terms above remain part of the recording identity.
    def base(value):
        value = unicodedata.normalize('NFKC', value)
        return text_key(re.sub(r'\([^)]*\)|【[^】]*】|\[[^]]*\]', '', value))
    return bool(base(wanted)) and base(wanted) == base(actual)
