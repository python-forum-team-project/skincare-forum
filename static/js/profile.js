const changePhoto = document.getElementById('change-photo');

changePhoto.addEventListener('click', () => {
    const photoSection = document.getElementById('profile-photo');
    photoSection.open = true;
    photoSection.querySelector('summary').focus({preventScroll: true});
});
