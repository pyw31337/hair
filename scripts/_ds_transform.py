"""렛츠헤어 디자인시스템 이행 변환 (2026-12-12).

저장소 루트에서 실행하면 7파일(진입 HTML 3종 + CSS 4종)을 변환한다.
순서: 진입 HTML 토큰 링크·캐시버스터 → design-system.css 루트 매핑 →
CSS 리터럴 치환 → lds-controls 의미 충돌 수정 → 인라인 style 블록.
각 치환은 횟수를 assert로 검증하고, 마지막에 치환 횟수를 출력한다.
"""
import collections
import pathlib
import re

E = pathlib.Path('.')
counts = collections.Counter()

TOKENS_LINK = '<link rel="stylesheet" href="https://pyw31337.github.io/lets/sdk/lds-tokens.css?v=1.0.0">'
BASE_LINK = '<link rel="stylesheet" href="https://pyw31337.github.io/lets/sdk/lds-base.css?v=1.0.0">'


def exact(path, pairs, label):
    s = path.read_text()
    for old, new, want in pairs:
        got = s.count(old)
        assert got == want, f'{path}: {old!r} count {got} != {want}'
        s = s.replace(old, new)
        counts[label] += got
    path.write_text(s)


exact(E / 'index.html', [
    ('<link href="css/common.css?v=20261210a" rel="stylesheet" />',
     TOKENS_LINK + '\n' + BASE_LINK + '\n'
     '<link href="css/common.css?v=20261212a" rel="stylesheet" />', 1),
    ('css/design-system.css?v=20261210a', 'css/design-system.css?v=20261212a', 1),
    ('<link href="css/checkbox.css" rel="stylesheet" />',
     '<link href="css/checkbox.css?v=20261212a" rel="stylesheet" />', 1),
    ('<link href="css/lds-controls.css" rel="stylesheet" />',
     '<link href="css/lds-controls.css?v=20261212a" rel="stylesheet" />', 1),
], 'index token links/cachebuster')
exact(E / 'studio.html', [
    ('<link href="css/lds-controls.css" rel="stylesheet" />',
     TOKENS_LINK + '\n' + BASE_LINK + '\n'
     '<link href="css/lds-controls.css?v=20261212a" rel="stylesheet" />', 1),
], 'studio token links/cachebuster')
exact(E / '404.html', [
    ('<style>', TOKENS_LINK + '\n' + BASE_LINK + '\n<style>', 1),
], '404 token links')

FS_REM = {'0.8': 'fs-sm, 13', '0.8125': 'fs-sm, 13', '0.82': 'fs-sm, 13',
          '0.84': 'fs-sm, 13', '0.85': 'fs-sm, 13', '0.86': 'fs-sm, 13',
          '0.875': 'fs-body, 15', '0.88': 'fs-body, 15', '0.9': 'fs-body, 15',
          '0.92': 'fs-body, 15', '0.9375': 'fs-body, 15', '0.94': 'fs-body, 15',
          '0.95': 'fs-body, 15',
          '1': 'fs-lg, 17', '1.05': 'fs-lg, 17', '1.1': 'fs-lg, 17',
          '1.125': 'fs-lg, 17', '1.15': 'fs-lg, 17', '1.16': 'fs-lg, 17',
          '1.25': 'fs-h3, 20', '1.3': 'fs-h3, 20',
          '1.4': 'fs-h2, 24', '1.42': 'fs-h2, 24', '1.7': 'fs-h2, 24',
          '2': 'fs-h1, 32'}
FS_PX = {'12': 'fs-caption, 12', '12.5': 'fs-caption, 12',
         '13': 'fs-sm, 13', '13.5': 'fs-sm, 13',
         '14': 'fs-body, 15', '15': 'fs-body, 15', '17': 'fs-lg, 17'}
SP = {'4': 'sp-1, 4', '5': 'sp-1, 4',
      '6': 'sp-2, 8', '7': 'sp-2, 8', '8': 'sp-2, 8', '9': 'sp-2, 8',
      '10': 'sp-3, 12', '11': 'sp-3, 12', '12': 'sp-3, 12', '13': 'sp-3, 12',
      '14': 'sp-4, 16', '15': 'sp-4, 16', '16': 'sp-4, 16', '17': 'sp-4, 16',
      '18': 'sp-5, 20', '20': 'sp-5, 20',
      '22': 'sp-6, 24', '24': 'sp-6, 24', '26': 'sp-6, 24', '28': 'sp-6, 24',
      '30': 'sp-8, 32', '32': 'sp-8, 32', '34': 'sp-8, 32', '36': 'sp-8, 32',
      '38': 'sp-10, 40', '40': 'sp-10, 40',
      '44': 'sp-12, 48', '46': 'sp-12, 48', '48': 'sp-12, 48', '52': 'sp-12, 48',
      '56': 'sp-16, 64', '60': 'sp-16, 64', '64': 'sp-16, 64',
      '72': 'sp-16, 64', '80': 'sp-16, 64'}
RADIUS = {'3': 'r-sm, 6', '4': 'r-sm, 6', '5': 'r-sm, 6', '6': 'r-sm, 6',
          '7': 'r-md, 10', '8': 'r-md, 10', '9': 'r-md, 10', '10': 'r-md, 10',
          '12': 'r-lg, 16', '14': 'r-lg, 16', '16': 'r-lg, 16',
          '20': 'r-xl, 24', '30': 'r-xl, 24',
          '99': 'r-full, 999', '999': 'r-full, 999', '9999': 'r-full, 999'}
FW = {'100': '400', '650': '600', '900': '800'}


def tok(spec):
    name, val = spec.split(', ')
    return f'var(--lds-{name}, {val}px)'


def decl_sub(s, props, mapping, label):
    def repl(m):
        if 'clamp(' in m.group(2) or 'var(' in m.group(2) or 'calc(' in m.group(2) \
                or 'max(' in m.group(2):
            return m.group(0)

        def one(mm):
            v = mm.group(1)
            if v in mapping:
                counts[f'{label} {v}'] += 1
                return tok(mapping[v])
            return mm.group(0)
        return m.group(1) + re.sub(r'(?<![0-9.\-])([0-9]+(?:\.[0-9]+)?)px\b', one, m.group(2))
    return re.sub(r'((?:' + props + r')\s*:\s*)([^;}]+)', repl, s)


def font_size_rules(s):
    s, n = re.subn(r'font-size:\s*max\(12px,\s*[0-9.]+rem\)',
                   'font-size: var(--lds-fs-caption, 12px)', s)
    counts['fs max-floor->caption'] += n
    s, n = re.subn(r'font-size:\s*clamp\(0\.625rem,[^)]*\)',
                   'font-size: var(--lds-fs-caption, 12px)', s)
    counts['fs clamp-under-12->caption'] += n
    s, n = re.subn(r'font-size:\s*clamp\(2\.75rem,\s*6vw,\s*4rem\)',
                   'font-size: var(--lds-fs-display, clamp(32px, 5vw, 48px))', s)
    counts['fs clamp->display'] += n
    s, n = re.subn(r'font-size:\s*clamp\(22px,\s*6vw,\s*28px\)',
                   'font-size: clamp(20px, 6vw, 24px)', s)
    counts['fs clamp bounds'] += n
    s, n = re.subn(r'font-size:\s*(?:2\.75|4)rem(?=\s*[;}])',
                   'font-size: var(--lds-fs-display, clamp(32px, 5vw, 48px))', s)
    counts['fs large->display'] += n

    def rem_repl(m):
        v = m.group(2)
        if v in FS_REM:
            counts[f'fs {v}rem'] += 1
            return m.group(1) + tok(FS_REM[v])
        return m.group(0)
    s = re.sub(r'(font-size:\s*)([0-9.]+)rem(?=\s*[;}])', rem_repl, s)
    s = decl_sub(s, r'font-size', FS_PX, 'fs px')
    return s


def literal_rules(s):
    s = font_size_rules(s)
    s = decl_sub(s, r'(?:margin|padding)(?:-[a-z]+)?|gap|row-gap|column-gap', SP, 'spacing')
    s = decl_sub(s, r'border-radius', RADIUS, 'radius')

    def fw(m):
        if m.group(2) in FW:
            counts[f"font-weight {m.group(2)}"] += 1
            return m.group(1) + FW[m.group(2)]
        return m.group(0)
    s = re.sub(r'(font-weight:\s*)([0-9]+)\b', fw, s)
    s, n = re.subn(r'(min-height:\s*)44px\b', r'\g<1>var(--lds-hit, 44px)', s)
    counts['min-height 44'] += n
    return s


p = E / 'css/design-system.css'
exact(p, [
    ('  --lh-radius-xs: 6px;', '  --lh-radius-xs: var(--lds-r-sm, 6px);', 1),
    ('  --lh-radius-sm: 10px;', '  --lh-radius-sm: var(--lds-r-md, 10px);', 1),
    ('  --lh-radius-md: 16px;', '  --lh-radius-md: var(--lds-r-lg, 16px);', 1),
    ('  --lh-radius-lg: 24px;', '  --lh-radius-lg: var(--lds-r-xl, 24px);', 1),
    ('  --lh-radius-xl: 32px;', '  --lh-radius-xl: var(--lds-r-xl, 24px);', 1),
    ('  --lh-radius-pill: 9999px;', '  --lh-radius-pill: var(--lds-r-full, 999px);', 1),
    ('  --lh-space-1: 4px;', '  --lh-space-1: var(--lds-sp-1, 4px);', 1),
    ('  --lh-space-2: 8px;', '  --lh-space-2: var(--lds-sp-2, 8px);', 1),
    ('  --lh-space-3: 12px;', '  --lh-space-3: var(--lds-sp-3, 12px);', 1),
    ('  --lh-space-4: 16px;', '  --lh-space-4: var(--lds-sp-4, 16px);', 1),
    ('  --lh-space-5: 20px;', '  --lh-space-5: var(--lds-sp-5, 20px);', 1),
    ('  --lh-space-6: 24px;', '  --lh-space-6: var(--lds-sp-6, 24px);', 1),
    ('  --lh-space-7: 32px;', '  --lh-space-7: var(--lds-sp-8, 32px);', 1),
    ('  --lh-space-8: 40px;', '  --lh-space-8: var(--lds-sp-10, 40px);', 1),
    ('  --lh-touch-target: 44px;', '  --lh-touch-target: var(--lds-hit, 44px);', 1),
    ('  --lh-safe-left: env(safe-area-inset-left, 0px);',
     '  --lh-safe-left: env(safe-area-inset-left, 0px);\n'
     '  /* 디자인시스템 이행: 핑크 액센트 배리에이션만 토큰으로 덮어쓴다.\n'
     '     종이색·잉크·선 색은 밝은 바탕 전용이라 리터럴로 유지한다\n'
     '     (다크에서 뒤집히는 토큰에 매핑하면 종이 바탕과 충돌). */\n'
     '  --lds-accent: #f35381; --lds-accent-deep: #cc2f5e;\n'
     '  --lds-accent-soft: #fff0f5; --lds-focus: #0062d2;\n'
     '  /* JS 인라인 스타일이 쓰던 미정의 이름 별칭 */\n'
     '  --lh-surface-subtle: var(--lh-surface-soft);\n'
     '  --lh-text-muted: var(--lh-muted);', 1),
    ('  font-family: "Pretendard Variable", "Pretendard", -apple-system, BlinkMacSystemFont, "Apple SD Gothic Neo", "Malgun Gothic", system-ui, sans-serif;',
     '  font-family: var(--lds-font-sans, "Pretendard Variable", Pretendard, sans-serif);', 1),
    ('  max-width: 820px;', '  max-width: var(--lds-page-max-narrow, 880px);', 1),
    ('    max-width: 900px;', '    max-width: var(--lds-page-max-narrow, 880px);', 1),
], 'design-system mapping')
p.write_text(literal_rules(p.read_text()))

p = E / 'css/common.css'
exact(p, [
    ('.form_notice textarea.inbox {\n    width: 100%;\n    height: 64px;\n'
     '    padding: 8px 12px;\n    border: 1.5px solid #e5e7eb;\n'
     '    border-radius: 10px;\n    font-size: 0.82rem;',
     '.form_notice textarea.inbox {\n    width: 100%;\n    height: 64px;\n'
     '    padding: 8px 12px;\n    border: 1.5px solid #e5e7eb;\n'
     '    border-radius: 10px;\n    font-size: var(--lds-input-fs, 16px);', 1),
], 'common input')
p.write_text(literal_rules(p.read_text()))

p = E / 'css/checkbox.css'
p.write_text(literal_rules(p.read_text()))

p = E / 'css/lds-controls.css'
s = p.read_text()
s, n = re.subn(r'var\(--lds-muted, #f1f3f6\)', 'var(--lds-surface-2, #fcf6f9)', s)
assert n == 7, f'lds-controls muted semantics: {n}'
counts['lds-controls muted->surface-2'] += n
p.write_text(s)
exact(p, [
    ('/* ---- 렛츠헤어 · 토큰 브리지 ---- */\n'
     ':root {\n'
     '  --lds-accent: var(--lh-pink, #f35381); --lds-accent-deep: var(--lh-pink-active, #cc2f5e);\n'
     '  --lds-ink: var(--lh-ink, #1e1924); --lds-ink-2: var(--lh-muted-strong, #3f3642); --lds-ink-3: var(--lh-muted, #5a505e);\n'
     '  --lds-line: var(--lh-line, #e8dce4); --lds-line-strong: #d9c9d4;\n'
     '  --lds-surface: var(--lh-surface, #ffffff); --lds-muted: var(--lh-surface-soft, #fcf6f9);\n'
     '  --lds-surface-inverse: var(--lh-ink, #1e1924); --lds-ink-inverse: #ffffff;\n'
     '  --lds-negative: var(--lh-danger, #c92557);\n'
     '}',
     '/* 토큰은 lets SDK 단일 원본(lds-tokens.css)이 정의하고,\n'
     '   design-system.css가 액센트 배리에이션만 덮는다. */\n'
     ':root {\n'
     '  --lds-negative: var(--lds-danger, #d33a3a);\n'
     '}', 1),
    ('color: var(--sub2, #5F5F58);', 'color: var(--lds-muted, #64748b);', 1),
], 'lds-controls bridge')
s = p.read_text()
s = font_size_rules(s)
s = decl_sub(s, r'border-radius', RADIUS, 'controls radius')
s, n = re.subn(r'(font-weight:\s*)650\b', r'\g<1>600', s)
counts['controls font-weight 650'] += n
p.write_text(s)

for name in ['index.html', 'studio.html', '404.html']:
    p = E / name
    s = p.read_text()

    def style_repl(m):
        counts['inline style blocks'] += 1
        return m.group(1) + literal_rules(m.group(2)) + m.group(3)
    s2 = re.sub(r'(<style[^>]*>)(.*?)(</style>)', style_repl, s, flags=re.S)
    assert s2 != s, name
    p.write_text(s2)

for k in sorted(counts):
    print(k, counts[k])
print('total', sum(counts.values()))
