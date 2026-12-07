const resendButton = document.querySelector('.verification-resend-button');
const resendSeconds = Number(resendButton.dataset.seconds);

if (resendSeconds > 0) {
    const resendAt = performance.now() + resendSeconds * 1000;
    const countdown = setInterval(() => {
        const secondsLeft = Math.max(0, Math.ceil((resendAt - performance.now()) / 1000));

        if (secondsLeft === 0) {
            resendButton.textContent = 'Resend Verification Email';
            resendButton.disabled = false;
            clearInterval(countdown);
        } else {
            resendButton.textContent = 'Resend Verification Email (' + secondsLeft + 's)';
        }
    }, 1000);
}
