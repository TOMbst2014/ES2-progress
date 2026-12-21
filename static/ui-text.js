'use strict';
// Shared copy for BOTH Web and desktop. Edit ui-text.json, then refresh either UI.
let uiCopy = {};
function text(key, fallback = key) {
  return typeof uiCopy[key] === 'string' ? uiCopy[key] : fallback;
}
function textHtml(key, fallback = key) {
  return text(key, fallback).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
}
async function loadUiText() {
  const response = await fetch('/ui-text.json', {cache:'no-store'});
  if (!response.ok) throw new Error('无法读取 static/ui-text.json');
  uiCopy = await response.json();
  if (!uiCopy || Array.isArray(uiCopy) || typeof uiCopy !== 'object') throw new Error('ui-text.json 必须是 JSON 对象');
  document.title = text('app.title', document.title);
  document.querySelectorAll('[data-ui]').forEach(element => {
    element.textContent = text(element.dataset.ui, element.textContent);
  });
}
