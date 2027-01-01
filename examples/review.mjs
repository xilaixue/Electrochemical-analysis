// Optional manual control next to one result in the existing message, after host authorization.
// submitReview is provided by the host. The host authenticates the reviewer on the server.
export function attachReview(container, message, submitReview) {
  const {meta, type} = message;
  const previous = meta?.expert;
  if (type !== 'analysis' || typeof submitReview !== 'function' ||
      !/^[a-f0-9]{24}$/.test(meta?.run_id ?? '') ||
      !/^[a-f0-9]{64}$/.test(previous?.result_hash ?? '') ||
      !Number.isInteger(previous.revision) || previous.status === 'stale') return;
  const node = (parent, tag, label) => {
    const el = document.createElement(tag);
    if (label) el.textContent = label;
    parent.append(el);
    return el;
  };
  const box = node(container, 'details');
  box.className = 'bio-review';
  node(box, 'summary', '专家复核 · 当前结果');
  node(box, 'p', '仅记录本版意见。重算后需重新复核。' + (meta.synthetic ? ' 合成数据仅作演示。' : ''));
  if (previous.latest) node(box, 'p', '最近意见  ' + previous.latest.reason);
  const form = node(box, 'form');
  const select = node(node(form, 'label', '复核结论'), 'select');
  select.required = true;
  node(select, 'option', '请选择').value = '';
  if (['ready', 'review'].includes(meta.status) && ['screened', 'review'].includes(meta.screening?.grade))
    node(select, 'option', '认可本版').value = 'accept';
  node(select, 'option', '要求重算').value = 'changes';
  node(select, 'option', '否决本版').value = 'reject';
  const reason = node(node(form, 'label', '复核依据与建议'), 'textarea');
  reason.required = true;
  reason.maxLength = 1000;
  reason.rows = 3;
  const button = node(form, 'button', '保存本版意见');
  button.type = 'submit';
  const status = node(box, 'p');
  status.setAttribute('role', 'status');
  form.addEventListener('submit', async e => {
    e.preventDefault();
    if (button.disabled || !select.value || !reason.value.trim()) return;
    button.disabled = true;
    select.disabled = reason.disabled = true;
    status.textContent = '正在保存…';
    try {
      const saved = await submitReview(meta.run_id, {
        decision: select.value, reason: reason.value.trim(),
        result_hash: previous.result_hash, revision: previous.revision
      });
      if (saved?.run_id !== meta.run_id || saved?.revision !== previous.revision + 1 ||
          saved.status !== select.value) throw new Error('Unexpected review response');
      form.remove();
      status.textContent = '已保存本版复核意见。请刷新消息查看记录。';
    } catch {
      status.textContent = '尚未确认保存。请刷新复核记录，核实版本及权限后再试。';
    }
  });
  return box;
}
