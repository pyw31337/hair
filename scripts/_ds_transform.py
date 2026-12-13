import sys
from pathlib import Path

path = Path(sys.argv[1] if len(sys.argv) > 1 else 'index.html')
text = path.read_text(encoding='utf-8')

# 체크박스 사전 체크를 기존 코드(category 변수, perm->cb3, color->cb2, 그 외 cb1)로 복원
pairs = [
    ("if (selectedCategory === 'cut') $('#cb1').prop('checked', true);",
     "if (category === 'cut') $('#cb1').prop('checked', true);"),
    ("else if (selectedCategory === 'perm') $('#cb2').prop('checked', true);",
     "else if (category === 'perm') $('#cb3').prop('checked', true);"),
    ("else if (selectedCategory === 'color') $('#cb3').prop('checked', true);",
     "else if (category === 'color') $('#cb2').prop('checked', true);"),
    ("else if (selectedCategory === 'clinic') $('#cb4').prop('checked', true);",
     "else $('#cb1').prop('checked', true);"),
]
for old, new in pairs:
    assert text.count(old) == 1, f'체크박스 앵커 {old} {text.count(old)}건'
    text = text.replace(old, new, 1)

path.write_text(text, encoding='utf-8')
print('transform applied: checkbox pre-check restored')
