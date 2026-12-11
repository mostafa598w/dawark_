(() => {
  const categorySelects = document.querySelectorAll('select[name="category"]');

  categorySelects.forEach((select) => {
    const form = select.form;
    const customCategory = form?.querySelector('[name="custom_category"]');
    if (!customCategory) return;

    const fieldRow = customCategory.closest('p') || customCategory.parentElement;
    const updateCustomCategory = () => {
      const selectedLabel = select.options[select.selectedIndex]?.textContent.trim();
      const isOther = selectedLabel === 'أخرى';
      if (fieldRow) fieldRow.hidden = !isOther;
      customCategory.required = isOther;
      customCategory.setAttribute('aria-required', String(isOther));
    };

    select.addEventListener('change', updateCustomCategory);
    updateCustomCategory();
  });
})();
