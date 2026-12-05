const photoInputs = document.querySelectorAll('.photo-picker input[type="file"]');

for (const input of photoInputs) {
    const filename = document.getElementById(input.getAttribute('aria-describedby'));

    input.addEventListener('change', () => {
        const file = input.files[0];
        filename.textContent = file ? file.name : 'No file selected';
        filename.title = file ? file.name : '';
    });
}
