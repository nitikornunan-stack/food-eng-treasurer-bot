// ใช้คู่กับ point-motion.css โหลดแบบ <script src="point-motion.js" defer></script>
(() => {
  const calm = matchMedia('(prefers-reduced-motion: reduce)').matches;
  document.documentElement.classList.add('js');

  // 1) ไฮไลต์เมนูเลื่อนตามเมาส์/โฟกัส แล้วกลับมาที่หน้าปัจจุบัน
  document.querySelectorAll('.nav').forEach((nav) => {
    const move = (a) => {
      if (!a) { nav.removeAttribute('data-ind'); return; }
      nav.style.setProperty('--ind-x', a.offsetLeft + 'px');
      nav.style.setProperty('--ind-y', a.offsetTop + 'px');
      nav.style.setProperty('--ind-w', a.offsetWidth + 'px');
      nav.style.setProperty('--ind-h', a.offsetHeight + 'px');
      if (!nav.dataset.ind) { nav.dataset.ind = 'set'; requestAnimationFrame(() => { nav.dataset.ind = 'on'; }); }
    };
    const home = () => move(nav.querySelector('a[aria-current]'));
    nav.querySelectorAll('a').forEach((a) => {
      a.addEventListener('mouseenter', () => move(a));
      a.addEventListener('focus', () => move(a));
    });
    nav.addEventListener('mouseleave', home);
    nav.addEventListener('focusout', home);
    addEventListener('resize', home);
    document.fonts?.ready.then(home);
    home();
  });

  // 2) เลื่อนถึงแล้วค่อยขึ้น
  const reveals = document.querySelectorAll('.reveal');
  if (!calm && 'IntersectionObserver' in window) {
    const io = new IntersectionObserver((entries) => entries.forEach((e) => {
      if (e.isIntersecting) { e.target.classList.add('in'); io.unobserve(e.target); }
    }), { threshold: 0.12 });
    reveals.forEach((el) => io.observe(el));
  } else reveals.forEach((el) => el.classList.add('in'));

  // 3) ตัวเลขนับขึ้นครั้งเดียว: <span data-count="81.1" data-digits="1"></span>
  //    ค่าว่างหรือไม่ใช่ตัวเลข จะไม่ถูกแตะ (ห้ามกลายเป็น 0)
  document.querySelectorAll('[data-count]').forEach((el) => {
    const raw = el.dataset.count.trim();
    const end = Number(raw);
    if (raw === '' || !Number.isFinite(end)) return;
    const digits = Number(el.dataset.digits || 0);
    if (calm) { el.textContent = end.toFixed(digits); return; }
    const t0 = performance.now();
    const step = (now) => {
      const p = Math.min(1, Math.max(0, (now - t0) / 400));
      el.textContent = (end * (1 - Math.pow(1 - p, 3))).toFixed(digits);
      if (p < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  });
})();
