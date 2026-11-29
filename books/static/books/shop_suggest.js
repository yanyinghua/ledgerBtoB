/* 店铺基础数据智能选择：给带 data-shop-suggest 的输入框挂可搜索下拉。 */
(function () {
  'use strict';

  function init(input) {
    var url = input.getAttribute('data-suggest-url') || '/shop/suggest/';
    var wrapper = document.createElement('div');
    wrapper.className = 'position-relative';
    if (input.parentNode && input.parentNode.classList.contains('d-flex')) {
      wrapper.style.flex = '1 1 auto';
      wrapper.style.minWidth = '160px';
    }
    input.parentNode.insertBefore(wrapper, input);
    wrapper.appendChild(input);

    var listBox = document.createElement('div');
    listBox.className = 'list-group position-absolute w-100 shadow-sm';
    listBox.style.zIndex = '1050';
    listBox.style.top = '100%';
    listBox.style.display = 'none';
    wrapper.appendChild(listBox);

    // JS 可用时关闭原生 datalist 提示，避免两套候选重叠；无 JS 时仍保留回退。
    input.removeAttribute('list');
    input.setAttribute('autocomplete', 'off');
    input.setAttribute('role', 'combobox');
    input.setAttribute('aria-autocomplete', 'list');
    input.setAttribute('aria-expanded', 'false');

    var items = [];
    var active = -1;
    var seq = 0;
    var timer = null;
    var controller = null;

    function close() {
      listBox.style.display = 'none';
      input.setAttribute('aria-expanded', 'false');
      active = -1;
    }

    function clearList() {
      while (listBox.firstChild) {
        listBox.removeChild(listBox.firstChild);
      }
    }

    function setActive(index) {
      var buttons = listBox.querySelectorAll('button.list-group-item');
      if (!buttons.length) { return; }
      active = (index + buttons.length) % buttons.length;
      for (var i = 0; i < buttons.length; i++) {
        if (i === active) { buttons[i].classList.add('active'); }
        else { buttons[i].classList.remove('active'); }
      }
      buttons[active].scrollIntoView({ block: 'nearest' });
    }

    function selectValue(value) {
      input.value = value;
      close();
      input.dispatchEvent(new Event('input', { bubbles: true }));
      input.dispatchEvent(new Event('change', { bubbles: true }));
      input.focus();
    }

    function render(results) {
      clearList();
      items = Array.isArray(results) ? results : [];
      if (!items.length) {
        var empty = document.createElement('div');
        empty.className = 'list-group-item text-muted small';
        empty.textContent = '无匹配店铺';
        listBox.appendChild(empty);
      } else {
        items.forEach(function (item) {
          var btn = document.createElement('button');
          btn.type = 'button';
          btn.className = 'list-group-item list-group-item-action py-1';
          btn.setAttribute('data-value', item.value || '');
          var name = document.createElement('div');
          name.className = 'small fw-semibold';
          name.textContent = item.value || '';
          var meta = document.createElement('div');
          meta.className = 'small text-muted';
          meta.textContent = item.entity ? ('客户主体：' + item.entity)
            : (item.registered_name ? ('工商：' + item.registered_name) : '店铺基础数据');
          btn.appendChild(name);
          btn.appendChild(meta);
          btn.addEventListener('click', function (e) {
            e.preventDefault();
            selectValue(btn.getAttribute('data-value'));
          });
          listBox.appendChild(btn);
        });
      }
      active = -1;
      listBox.style.display = 'block';
      input.setAttribute('aria-expanded', 'true');
    }

    function fetchSuggest(q) {
      if (timer) { clearTimeout(timer); timer = null; }
      if (controller) { controller.abort(); controller = null; }
      var mySeq = ++seq;
      var canAbort = typeof AbortController !== 'undefined';
      if (canAbort) { controller = new AbortController(); }
      var opts = { credentials: 'same-origin', headers: { 'X-Requested-With': 'XMLHttpRequest' } };
      if (canAbort) { opts.signal = controller.signal; }
      fetch(url + '?q=' + encodeURIComponent(String(q || '').slice(0, 100)) + '&limit=10', opts)
        .then(function (resp) { return resp.ok ? resp.json() : { results: [] }; })
        .then(function (data) {
          if (mySeq !== seq) { return; }
          render(data && data.results);
        })
        .catch(function () { if (mySeq === seq) { render([]); } });
    }

    input.addEventListener('input', function () {
      if (timer) { clearTimeout(timer); }
      timer = setTimeout(function () { fetchSuggest(input.value.trim()); }, 200);
    });
    input.addEventListener('focus', function () { fetchSuggest(input.value.trim()); });
    input.addEventListener('keydown', function (e) {
      var buttons = listBox.querySelectorAll('button.list-group-item');
      if (e.key === 'ArrowDown') {
        e.preventDefault();
        if (!buttons.length) { return; }
        if (listBox.style.display === 'none') { render(items); }
        setActive(active + 1);
      } else if (e.key === 'ArrowUp') {
        e.preventDefault();
        if (!buttons.length) { return; }
        if (listBox.style.display === 'none') { render(items); }
        setActive(active - 1);
      } else if (e.key === 'Enter') {
        if (listBox.style.display !== 'none' && active >= 0 && buttons[active]) {
          e.preventDefault();
          selectValue(buttons[active].getAttribute('data-value'));
        }
      } else if (e.key === 'Escape' || e.key === 'Tab') {
        close();
      }
    });
    document.addEventListener('click', function (e) {
      if (!wrapper.contains(e.target)) { close(); }
    });
  }

  function boot() {
    var inputs = document.querySelectorAll('[data-shop-suggest]');
    for (var i = 0; i < inputs.length; i++) { init(inputs[i]); }
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot);
  } else {
    boot();
  }
})();
