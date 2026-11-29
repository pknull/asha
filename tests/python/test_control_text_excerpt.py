"""Redact whole sources before retaining text; deterministic adversarial coverage."""
import random
import re
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

from lib.control.text import redacted_excerpt, _cut_head, _cut_tail

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'plugins/session/tools'))
from recovery_state import _redact

SEED = 730219
CASES = 3008  # Eight targeted regressions plus 3,000 generated messages.


def leak_cases():
    secret = 'FAKEquartz79Lantern53Credential'
    key = 'FAKE7seedQ9stoneM2glassR4cloudK8'
    pem = '-----BEGIN PRIVATE KEY-----\n' + key + '\n-----END PRIVATE KEY-----'
    yield 'word ' * 80 + 'password: ' + secret + ' ' + 'tail ' * 45, secret
    yield 'word ' * 31 + 'ghp_' + secret + ' ' + 'tail ' * 100, secret
    yield ('word ' * 100 + pem + ' Short closing sentence.')[-579:], key
    yield 'word ' * 100 + '-----BEGIN PRIVATE KEY-----\n' + key, key
    yield 'word ' * 120 + 'password: "' + secret + '"' + ' ' * 440, secret
    jwt = 'eyJ' + 'a' * 145 + '.eyJ' + 'b' * 145 + '.end'
    yield 'word ' * 120 + jwt + ' = VALUE', jwt
    yield 'x' * 300 + ';db_password: ' + secret, secret
    yield 'gh\x00p_' + secret, secret


def oracle_sources(value):
    value = value.replace('\x00', '').replace('\ue000', '').strip()
    sources = [value[:8000], value[-64000:]] if len(value) > 72000 else [value]
    clean = []
    for source in sources:
        lost_quote = False
        pieces, end = [], 0
        for match in re.finditer(r'\S+', source):
            token = match[0]
            ascii_run = 0
            for char in token:
                ascii_run = ascii_run + 1 if '!' <= char <= '~' else 0
                if ascii_run > 128:
                    lost_quote |= '"' in token[:-64] or "'" in token[:-64]
                    token = '\ue000' + token[-64:]
                    break
            pieces.extend((source[end:match.start()], token))
            end = match.end()
        source = ''.join(pieces) + source[end:]
        markers = source.count('\ue000')
        source = _redact(source)
        if (lost_quote or source.count('\ue000') != markers or
                re.search(r'-----BEGIN|-----END|PRIVATE KEY-----', source, re.IGNORECASE)):
            clean.append('')
            continue
        for _ in range(8):
            replaced = re.sub(r'''\ue000\S*[ \t]*[:=][ \t]*("[^"\n]*"|'[^'\n]*'|\S+)|\ue000\S*''',
                              lambda m: m[1] if m.lastindex and m[1].startswith('\ue000') else '\ue000', source)
            if replaced == source:
                break
            source = replaced
        else:
            clean.append('')
            continue
        clean.append(re.sub(r'[\x01-\x1f\x7f-\x9f]', ' ', source.replace('\ue000', '[long-token-omitted]')))
    return clean


class ExcerptTests(unittest.TestCase):
    def excerpt(self, value, **kwargs):
        return redacted_excerpt(value, _redact, head=160, tail=240, **kwargs)

    def assert_secret_absent(self, secret, result):
        for offset in range(len(secret) - 7):
            self.assertNotIn(secret[offset:offset + 8], result or '')

    def test_long_token_with_bell_in_url_password_does_not_leak(self):
        value = 'before now chapter https://user:XoQRrkPI\x07QezlyNci8@host.invalid/p' + 'a' * 200
        result, clipped = self.excerpt(value)
        for secret in ('XoQRrkPIQezlyNci8', 'XoQRrkPI', 'QezlyNci8'):
            self.assert_secret_absent(secret, result)
        self.assertEqual((result, clipped), ('before now chapter [long-token-omitted]', False))

    def test_long_tokens_with_interrupted_secrets_do_not_leak(self):
        for interruption in ('\x07', '\x1b', 'é'):
            for prefix in ('https://user:', 'password='):
                for keep_newlines in (False, True):
                    with self.subTest(interruption=repr(interruption), prefix=prefix,
                                      keep_newlines=keep_newlines):
                        value = ('before now chapter ' + prefix + 'XoQRrkPI' + interruption
                                 + 'QezlyNci8@host.invalid/p' + 'a' * 200)
                        result, clipped = self.excerpt(value, keep_newlines=keep_newlines)
                        for secret in ('XoQRrkPIQezlyNci8', 'XoQRrkPI', 'QezlyNci8'):
                            self.assert_secret_absent(secret, result)
                        self.assertEqual((result, clipped),
                                         ('before now chapter [long-token-omitted]', False))

    def test_non_latin_paragraph_is_omitted_only_with_a_glued_long_ascii_run(self):
        paragraph = '月明かりの森を歩く。' * 30
        self.assertEqual(len(paragraph), 300)
        self.assertEqual(self.excerpt(paragraph), (paragraph, False))
        self.assertEqual(self.excerpt(paragraph + 'A' * 200), ('[long-token-omitted]', False))

    def test_long_token_retains_the_suffix_of_the_whole_token_until_redaction(self):
        value = '森' * 20 + 'A' * 129 + '月' * 80
        redact = mock.Mock(wraps=_redact)
        self.assertEqual(redacted_excerpt(value, redact, head=160, tail=240),
                         ('[long-token-omitted]', False))
        redact.assert_called_once_with('\ue000' + '月' * 64)

    def test_long_non_ascii_sequences_are_excerpted_in_linear_time(self):
        cases = [('non_ascii', 'é' * 200000),
                 ('interrupted_ascii', (('A' * 100 + 'é') * 2000)[:200000])]
        for name, value in cases:
            with self.subTest(shape=name):
                self.assertEqual(len(value), 200000)
                started = time.monotonic()
                result, clipped = self.excerpt(value)
                elapsed = time.monotonic() - started
                print(f'FX5 linear: shape={name} characters={len(value)} seconds={elapsed:.6f}')
                self.assertLess(elapsed, 1)
                self.assertTrue(clipped)
                self.assertIsNotNone(result)
                self.assertNotIn('[long-token-omitted]', result)
                self.assertLessEqual(len(result), 407)
                first, separator, last = result.partition(' [...] ')
                self.assertEqual(separator, ' [...] ')
                self.assertTrue(first)
                self.assertTrue(last)
                self.assertTrue(value.startswith(first))
                self.assertTrue(value.endswith(last))

    def test_t1_consumed_private_marker_poisons_source(self):
        pw = ''.join(random.Random(41).choices('abcdefGHIJKL23456789', k=36))
        cases = [
            'token: https://user:' + 'A' * 110 + ';' + pw + '@db.example.com/x',
            'token: x,password="' + 'A' * 150 + ';' + pw + '"',
            'token: "see https://u:' + 'A' * 150 + '"' + pw + '@host',
        ]
        for value in cases:
            with self.subTest(value=value):
                result, _ = self.excerpt(value)
                self.assert_secret_absent(pw, result)
                self.assertIsNone(result)
        # A redactor introducing a marker is just as unsafe as consuming one.
        self.assertEqual(redacted_excerpt('ordinary prose', lambda text: text + '\ue000',
                                          head=160, tail=240), (None, False))

    def test_t2_shortened_identifier_omits_its_value(self):
        pw = ''.join(random.Random(42).choices('abcdefGHIJKL23456789', k=36))
        label = 'password_' + 'a' * 130
        cases = [label + ' = ' + pw, (label + ' = ') * 256 + pw]
        for separator in (' = ', '\t:\t', '= ', ': ', '=', ':'):
            for value in (pw, '"' + pw + ' phrase"', "'" + pw + " phrase'"):
                cases.extend((label + separator + value,
                              label + separator + label + separator + value,
                              label + ' ' + label + separator + value,
                              label + separator + '"' + 'A' * 150 + pw + '"',
                              label + separator + '"' + 'A' * 150 + ' ' + pw + '"'))
        for value in cases:
            with self.subTest(value=value):
                result, _ = self.excerpt(value)
                self.assert_secret_absent(pw, result)

    def test_t3_surviving_end_and_lowercase_pem_poison_source(self):
        pw = ''.join(random.Random(43).choices('abcdefGHIJKL23456789', k=36))
        cases = [
            'head ' * 1800 + '-----BEGIN RSA PRIVATE KEY-----\n' + 'body ' * 15000
            + pw + '\n-----END RSA PRIVATE KEY-----' + 'A' * 130,
            '-----begin rsa private key-----\n' + pw + '\n-----end rsa private key-----',
            '-----begin unfinished marker ' + pw,
            pw + ' -----end orphaned footer',
            pw + ' private key-----',
        ]
        for value in cases:
            with self.subTest(value=value[-200:]):
                result, _ = self.excerpt(value)
                self.assert_secret_absent(pw, result)
        self.assertTrue(self.excerpt(cases[0])[0].startswith('head '))

    def test_t4_controls_are_blanked_only_after_redaction(self):
        pw = ''.join(random.Random(44).choices('abcdefGHIJKL23456789', k=36))
        cases = [('password=hunter\x1b2TAIL', 'password=[REDACTED]'),
                 ('https://user:pa\x07ssTAIL@host', 'https://[REDACTED]@host'),
                 ('password=hunter\x1b' + pw, 'password=[REDACTED]'),
                 ('https://user:pa\x07' + pw + '@host', 'https://[REDACTED]@host')]
        for keep_newlines in (False, True):
            for value, expected in cases:
                with self.subTest(value=value, keep_newlines=keep_newlines):
                    result, _ = self.excerpt(value, keep_newlines=keep_newlines)
                    self.assert_secret_absent(pw, result)
                    self.assertEqual(result, expected)
        # Controls separate ASCII runs, but must reach the redactor unchanged.
        value = 'A' * 100 + '\x1b' + 'B' * 100
        redact = mock.Mock(side_effect=str)
        self.assertEqual(redacted_excerpt(value, redact, head=160, tail=240),
                         (value.replace('\x1b', ' '), False))
        redact.assert_called_once_with(value)

    def test_t5_long_runs_are_ascii_and_omission_is_one_token(self):
        paragraph = '静かな森を歩く。' * 25
        self.assertEqual(len(paragraph), 200)
        self.assertEqual(self.excerpt(paragraph), (paragraph, False))
        self.assertEqual(self.excerpt('A' * 300), ('[long-token-omitted]', False))
        pw = ''.join(random.Random(45).choices('abcdefGHIJKL23456789', k=300))
        self.assert_secret_absent(pw, self.excerpt(pw)[0])

    def test_types_controls_marker_and_deadline(self):
        for value in (None, 9, [], {}):
            self.assertEqual(self.excerpt(value), (None, False))
        self.assertEqual(self.excerpt(' \x00a\ue000b\x01c\x85d\n\te '), ('ab c d  e', False))
        self.assertEqual(self.excerpt('a\n\tb\rc', keep_newlines=True), ('a\n\tb c', False))
        self.assertEqual(self.excerpt('\x00\x7f'), (None, False))
        redact = mock.Mock(side_effect=AssertionError('expired'))
        self.assertEqual(redacted_excerpt('words', redact, head=1, tail=1, deadline=0), (None, False))
        redact.assert_not_called()
        with self.assertRaisesRegex(ValueError, 'broken'):
            redacted_excerpt('words', mock.Mock(side_effect=ValueError('broken')), head=1, tail=1)

    def test_boundaries_and_exact_whole_threshold(self):
        for value, head, tail in [('abc', '', ''), ('abc def', 'abc', 'def'),
                                  (' abc ', ' abc', 'abc '), ('日本語', '日本語', '日本語'),
                                  ('abc日def', 'abc日', '日def')]:
            self.assertEqual(_cut_tail(value), head)
            self.assertEqual(_cut_head(value), tail)
        self.assertEqual(redacted_excerpt('ab cd ef gh', str, head=2, tail=2), ('ab cd ef gh', False))
        self.assertEqual(redacted_excerpt('abcdefghijkL', str, head=2, tail=2), (None, True))
        self.assertEqual(redacted_excerpt('日本語' * 30, str, head=10, tail=10),
                         (('日本語' * 30)[:10] + ' [...] ' + ('日本語' * 30)[-10:], True))

    def test_whole_threshold_sources_and_shrink_guard(self):
        for length in (72000, 72001):
            message = ('word ' * 15000)[:length].rstrip()
            # Keep the requested length after stripping.
            message = message.ljust(length - 1) + 'z'
            redact = mock.Mock(side_effect=str)
            redacted_excerpt(message, redact, head=160, tail=240)
            self.assertEqual([len(c.args[0]) for c in redact.call_args_list],
                             [72000] if length == 72000 else [8000, 64000])
        redact = mock.Mock(side_effect=['short first', 'short last'])
        self.assertEqual(redacted_excerpt('word ' * 15000, redact, head=160, tail=240), (None, True))

    def test_poisoned_sources_are_dropped(self):
        for text in ('-----BEGIN unfinished marker secret', 'seed PRIVATE KEY----- tail'):
            self.assertEqual(self.excerpt(text), (None, False))
        text = 'head ' * 20000 + 'FAKEseed PRIVATE KEY----- closing'
        result, clipped = self.excerpt(text)
        self.assertTrue(clipped)
        self.assertTrue(result.startswith('head '))
        self.assertNotIn('FAKEseed', result)

    def test_long_run_limit_and_no_retained_suffix(self):
        for length in (128, 129, 300):
            value = 'q' * length
            result, _ = self.excerpt(value)
            self.assertEqual(result, value if length == 128 else '[long-token-omitted]')
        for text, secret in leak_cases():
            result, _ = self.excerpt(text)
            for i in range(len(secret) - 7):
                self.assertNotIn(secret[i:i + 8], result or '')

    def test_property(self):
        started = time.monotonic()
        rng = random.Random(SEED)
        prefixes = ['gho_', 'ghp_', 'ghs_', 'ghu_', 'ghr_', 'github_pat_', 'glpat-', 'sk-',
                    'xoxa-', 'xoxb-', 'xoxp-', 'xoxr-', 'xoxs-', 'AIza', 'npm_']
        labels = ['api_key', 'api-key', 'token', 'secret', 'password', 'passwd', 'authorization',
                  'credential', 'credentials', 'auth', 'bearer']
        shapes = ('long_url_password', 'quoted_long_value', 'long_identifier',
                  'control_in_secret', 'glued_pem_end', 'lowercase_pem',
                  'interrupted_secret_long_tail')
        shape_counts = dict.fromkeys(shapes, 0)
        interrupted_forms = set()
        fixed = list(leak_cases())
        for case in range(CASES):
            secrets = []
            exercised = set()
            if case < len(fixed):
                message, secret = fixed[case]
                secrets.append(secret)
            else:
                # Exercise all four size bands without spending most of the
                # property budget repeatedly scanning near-identical huge prose.
                band = case % 100
                length = (rng.randrange(50, 400) if band < 70 else rng.randrange(400, 8001) if band < 90
                          else rng.randrange(8001, 72001) if band < 98 else rng.randrange(72001, 110001))
                words = [rng.choice(('oak', 'cloud', 'river', 'stone', 'lamp', 'tile')) for _ in range(40)]
                prose = ' '.join(words) + ' '
                message = (prose * (length // len(prose) + 1))[:length]
                insertions = []
                for n in range(rng.randrange(1, 4)):
                    value = ''.join(rng.choices('ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789', k=36))
                    family = (case + n) % (len(prefixes) + len(labels) * 4 + 6 + len(shapes))
                    if family < len(prefixes):
                        value = prefixes[family] + value
                        secret = value
                    elif family < len(prefixes) + len(labels) * 4:
                        index = family - len(prefixes)
                        label, form = labels[index // 4], index % 4
                        secret = label + ('=' if form % 2 else ': ') + (
                            '"' + value + ' phrase"' if form == 2 else "'" + value + " phrase'" if form == 3 else value)
                    else:
                        kind = family - len(prefixes) - len(labels) * 4
                        if kind < 2:
                            secret = ('Bearer ' if kind == 0 else 'Basic ') + value
                        elif kind == 2:
                            secret = 'https://fixture:' + value + '@example.invalid/path'
                        elif kind == 3:
                            value = 'eyJ' + value[:12] + '.eyJ' + value[12:24] + '.' + value[24:]
                            secret = value
                        elif kind == 4:
                            value = 'AKIA' + ''.join(rng.choices('ABCDEFGHIJKLMNOPQRSTUVWXYZ23456789', k=16))
                            secret = value
                        elif kind == 5:
                            body = value + '\n' + ('body ' * rng.choice((0, 100, 14000)))
                            secret = '-----BEGIN PRIVATE KEY-----\n' + body
                            if case % 3:
                                secret += '\n-----END PRIVATE KEY-----'
                        else:
                            shape = shapes[kind - 6]
                            exercised.add(shape)
                            run = 'A' * rng.randrange(129, 301)
                            if shape == 'long_url_password':
                                value = run + ';' + value
                                secret = ('token: ' if case % 2 else '') + 'https://fixture:' + value + '@example.invalid/x'
                            elif shape == 'quoted_long_value':
                                value = run + ';' + value
                                secret = rng.choice(labels) + ': "' + value + '"'
                            elif shape == 'long_identifier':
                                label = (rng.choice(labels) + '_').ljust(rng.randrange(70, 201), 'a')
                                secret = label + rng.choice((' = ', '\t:\t', '= ', ': ', '=', ':')) + value
                            elif shape == 'control_in_secret':
                                interrupted = value[:5] + rng.choice(('\x07', '\x1b')) + value[5:]
                                secret = ('password=' + interrupted if case % 2 else
                                          'https://fixture:' + interrupted + '@example.invalid/x')
                            elif shape == 'interrupted_secret_long_tail':
                                interruption = rng.choice(('\x07', '\x1b', 'é'))
                                prefix = 'password=' if case % 2 else 'https://fixture:'
                                interrupted_forms.add((prefix, interruption))
                                interrupted = value[:18] + interruption + value[18:]
                                secret = prefix + interrupted + '@example.invalid/x' + run
                            elif shape == 'glued_pem_end':
                                secret = ('-----BEGIN RSA PRIVATE KEY-----\n' + 'body ' * 15000
                                          + value + '\n-----END RSA PRIVATE KEY-----' + run)
                            else:
                                secret = '-----begin rsa private key-----\n' + value
                                if case % 2:
                                    secret += '\n-----end rsa private key-----'
                    secrets.append(value)
                    if case % 4 == 0:
                        secret = ''.join(rng.choices(rng.choice(('abcXYZ', '123456', 'a-b-', '!;:,')), k=300)) + ';' + secret
                    if case % 7 == 0:
                        # Insert inside an actual token, not just into prose.
                        at = secret.find(value) + min(2, len(value))
                        secret = secret[:at] + '\x00' + secret[at:]
                    offset = rng.randrange(len(message) + 1)
                    insertions.append((offset, secret))
                for offset, secret in sorted(insertions, reverse=True):
                    message = message[:offset] + ' ' + secret + ' ' + message[offset:]
            for shape in exercised:
                shape_counts[shape] += 1
            result, _ = self.excerpt(message)
            sources = oracle_sources(message)
            if len(sources) == 2 and result:
                # Each side must come from its own redacted source.
                first, _, last = result.partition('[...]')
                pairs = [(first, sources[0]), (last, sources[1])]
            else:
                pairs = [(result or '', sources[0])]
            for part, source in pairs:
                tokens = set(source.split())
                for token in part.split():
                    if token != '[...]':
                        self.assertIn(token, tokens, (case, token))
            for value in secrets:
                for offset in range(len(value) - 7):
                    self.assertNotIn(value[offset:offset + 8], result or '', (case, value, result))
        elapsed = time.monotonic() - started
        print(f'FX5 property: cases={CASES} seed={SEED} seconds={elapsed:.3f} shapes={shape_counts}')
        self.assertTrue(all(shape_counts.values()), shape_counts)
        self.assertEqual(interrupted_forms, {(prefix, interruption)
                                           for prefix in ('password=', 'https://fixture:')
                                           for interruption in ('\x07', '\x1b', 'é')})
        self.assertLess(elapsed, 20)


if __name__ == '__main__':
    unittest.main()
