// While a form is being sent, show it and block double clicks
addEventListener('submit', event => {
    const button = event.submitter;
    if (event.defaultPrevented || !button) return;
    button.dataset.label = button.textContent;
    button.textContent = 'Please wait…';
    button.disabled = true;
});

// The browser's Back button can bring the page back as it was, so restore the button
addEventListener('pageshow', () => {
    document.querySelectorAll('button[data-label]').forEach(button => {
        button.textContent = button.dataset.label;
        button.disabled = false;
    });
});

// Shows a comma-separated text box as tags. The box itself stays in the form, hidden,
// so the server gets the same text, and the page still works without JavaScript.
document.querySelectorAll('input[data-tags]').forEach(source => {
    const split = text => (text || '').split(',').map(tag => tag.trim()).filter(Boolean);
    const isNew = new Set(split(source.dataset.new));
    const required = source.required;
    let tags = split(source.value);

    const box = document.createElement('div');
    const list = document.createElement('ul');
    const entry = document.createElement('input');
    box.className = 'form-control tags';
    entry.id = source.id + '-entry';
    entry.placeholder = source.dataset.tags;
    entry.autocomplete = 'off';
    entry.setAttribute('aria-describedby', source.getAttribute('aria-describedby') || '');
    document.querySelector(`label[for="${source.id}"]`).htmlFor = entry.id;
    source.type = 'hidden';
    box.append(list, entry);
    source.after(box);

    function show() {
        source.value = tags.join(', ');
        entry.required = required && !tags.length;
        list.replaceChildren(...tags.map(tag => {
            const item = document.createElement('li');
            const remove = document.createElement('button');
            item.textContent = tag;
            item.classList.toggle('new', isNew.has(tag));
            remove.type = 'button';
            remove.textContent = '×';
            remove.setAttribute('aria-label', 'Remove ' + tag);
            remove.onclick = () => {
                tags = tags.filter(other => other !== tag);
                show();
                entry.focus();
            };
            item.append(remove);
            return item;
        }));
    }

    function add() {
        for (const tag of split(entry.value)) {
            if (!tags.some(other => other.toLowerCase() === tag.toLowerCase())) tags.push(tag);
        }
        entry.value = '';
        show();
    }

    entry.addEventListener('input', () => entry.value.includes(',') && add());
    entry.addEventListener('change', add); // leaving the box, for example to press Save
    entry.addEventListener('keydown', event => {
        if (event.key === 'Enter' && entry.value.trim()) {
            event.preventDefault();
            add();
        }
    });
    show();
});
