const toggle = document.querySelector('#toggle');
const menu = document.querySelector('#menu');

function setMenu(open) {
  toggle.setAttribute('aria-expanded', String(open));
  menu.classList.toggle('opened', open);
  if (open) menu.querySelector('a').focus();
}

toggle.addEventListener('click', () => setMenu(!menu.classList.contains('opened')));
document.addEventListener('click', event => {
  if (!toggle.contains(event.target)) setMenu(false);
});
document.addEventListener('keydown', event => {
  if (event.key === 'Escape' && menu.classList.contains('opened')) {
    setMenu(false);
    toggle.focus();
  }
});
document.addEventListener('focusin', event => {
  if (!event.target.closest('.bar')) setMenu(false);
});

const lightbox = document.querySelector('#lightbox');
const enlarged = lightbox.querySelector('img');
let opener;
for (const button of document.querySelectorAll('.plates button')) {
  button.addEventListener('click', () => {
    opener = button;
    const image = button.querySelector('img');
    document.querySelector('#caption').textContent = button.textContent;
    enlarged.src = image.src;
    enlarged.alt = image.alt;
    lightbox.showModal();
  });
}
lightbox.querySelector('button').onclick = () => lightbox.close();
lightbox.addEventListener('click', event => {
  if (event.target === lightbox) lightbox.close();
});
lightbox.addEventListener('close', () => opener.focus());
