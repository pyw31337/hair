import re
import sys
from pathlib import Path

path = Path(sys.argv[1] if len(sys.argv) > 1 else 'index.html')
text = path.read_text(encoding='utf-8')

# 1. 카카오 썸네일 URL: jhair -> hair
old_image = "imageUrl: 'https://pyw31337.github.io/jhair/image/1200x630.jpg',"
new_image = "imageUrl: 'https://pyw31337.github.io/hair/image/1200x630.jpg',"
assert text.count(old_image) == 1, f'카카오 썸네일 앵커 {text.count(old_image)}건'
text = text.replace(old_image, new_image, 1)

# 2. bookCurrentCatalogStyle(): 레시피 메모 유지 + 빈 시간 탐색
pattern = re.compile(
    r"[ \t]*// Target tomorrow for reservation slot\n"
    r".*?"
    r"showToast\(`✨ \$\{styleName\} 맞춤 레시피가 예약 상담 메모에 자동 등록되었습니다!`, 'success'\);\n",
    re.S,
)
matches = list(pattern.finditer(text))
assert len(matches) == 1, f'예약 블록 앵커 {len(matches)}건'
block = matches[0].group(0)
for needle in [
    'popup_reserve(y, m, d, yoil, 14);',
    "$('#cname').val(recipe);",
    "$('#cb1, #cb2, #cb3, #cb4').prop('checked', false);",
]:
    assert block.count(needle) == 1, f'예약 블록 내부 앵커 {needle} {block.count(needle)}건'

replacement = r'''    // 레시피를 요청사항에 남긴다: popup_reserve가 #cname을 비우고 이름 입력이 덮어써도 유지된다.
    const prevComment = $('#rcomment').val() || '';
    if (!prevComment.includes(recipe)) {
        $('#rcomment').val(prevComment ? prevComment + '\n' + recipe : recipe);
    }

    // Pre-check corresponding service checkbox
    $('#cb1, #cb2, #cb3, #cb4').prop('checked', false);
    if (selectedCategory === 'cut') $('#cb1').prop('checked', true);
    else if (selectedCategory === 'perm') $('#cb2').prop('checked', true);
    else if (selectedCategory === 'color') $('#cb3').prop('checked', true);
    else if (selectedCategory === 'clinic') $('#cb4').prop('checked', true);

    // 내일 14시부터 영업시간 내 첫 빈 시간을 최대 7일 탐색 (휴무일 제외)
    const startHour = Number(currentShop && currentShop.startHour) || 12;
    const endHour = Number(currentShop && currentShop.endHour) || 20;
    const dayNames = ['일', '월', '화', '수', '목', '금', '토'];
    let slot = null;
    let firstOpen = null;
    for (let offset = 1; offset <= 7 && !slot; offset++) {
        const date = new Date();
        date.setDate(date.getDate() + offset);
        const y = date.getFullYear();
        const m = date.getMonth() + 1;
        const d = date.getDate();
        if (getClosedDateInfo(y, m, d).closed) continue;
        const dateStr = getDateStr(y, m, d);
        const yoil = dayNames[date.getDay()];
        if (!firstOpen) firstOpen = { dateStr, yoil };
        const firstHour = offset === 1 ? Math.max(14, startHour) : startHour;
        for (let h = firstHour; h < endHour; h++) {
            const taken = liveReservations.some(r => Number(r.trash) !== 1 && r.reserve_date === dateStr && Number(r.reserve_time) === h);
            if (!taken) { slot = { y, m, d, yoil, h }; break; }
        }
    }

    if (!slot) {
        showToast('📅 앞으로 7일 안에 빈 시간이 없어요. 다른 날짜를 직접 선택해 주세요.', 'error');
        if (firstOpen) drop_date(firstOpen.dateStr, firstOpen.yoil);
        return;
    }

    popup_reserve(slot.y, slot.m, slot.d, slot.yoil, slot.h);
    $('#cname').val(recipe);
    showToast(`✨ ${styleName} 맞춤 레시피가 예약 상담 메모에 자동 등록되었습니다!`, 'success');
'''
text = text[:matches[0].start()] + replacement + text[matches[0].end():]

path.write_text(text, encoding='utf-8')
print('transform applied: thumbnail + catalog booking')
