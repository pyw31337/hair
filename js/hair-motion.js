/* 렛츠헤어 — LDS §32 마이크로인터랙션 연결(공용 SDK window.LDSMotion 호출만 한다).
   02 그 자리에서 펼치기: 달력 시간칸→예약 폼, 메뉴→사이드 메뉴, 카탈로그→카탈로그 패널,
   휴무 버튼→휴무 설정 모달을 FLIP 으로 잇는다. 07 당기면 늘어나기: 맨 위에서 당겨 새로고침. */
(function () {
  'use strict';
  function L() { return window.LDSMotion; }

  /* 마지막으로 누른 요소 — expandInPlace 의 출발 사각형 */
  var lastActivated = null;
  document.addEventListener('click', function (e) {
    var t = e.target && e.target.closest ? e.target.closest('.time, .catalog-menu, .btn-holiday-toggle, #headerHolidayBtn, .btn-holiday-link, .tenant-menu .aside, .aside .catalog-menu, button, a') : null;
    if (t) lastActivated = t;
  }, true);

  function wrap(name, targetSelector) {
    var orig = window[name];
    if (typeof orig !== 'function' || orig.__ldsExpandWrapped) return;
    var wrapped = function () {
      var args = arguments, self = this;
      var M = L();
      var src = lastActivated;
      if (!M || !M.expandInPlace || !src || !src.isConnected) return orig.apply(self, args);
      return M.expandInPlace(src, function () { return orig.apply(self, args); }, { target: targetSelector, duration: 280 });
    };
    wrapped.__ldsExpandWrapped = true;
    window[name] = wrapped;
  }

  function initExpand() {
    wrap('popup_reserve', '.formcover .form_reserve');
    wrap('popup_cancel', '.formcover .form_cancel');
    wrap('openCatalog', '#catalogPanel .catalog-card');
    wrap('openHolidayModal', '#modalHolidaySettings .lh-modal-card');
    wrap('menuopen', '#sideMenu');
  }

  /* 07 당기면 늘어나기 — 터치 기기에서 맨 위를 당기면 새로고침 */
  function initPull() {
    var M = L();
    if (!M || !M.bindPull) return;
    var coarse = window.matchMedia && window.matchMedia('(pointer: coarse)').matches;
    if (!coarse) return;
    if (document.documentElement.__ldsPullBound) return;
    M.bindPull(document.documentElement, {
      content: document.body,
      threshold: 72,
      onRefresh: function () { window.location.reload(); }
    });
  }

  function init() {
    initExpand();
    initPull();
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();
