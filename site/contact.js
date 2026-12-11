// Contact form helpers: pre-select the topic from ?topic=..., and show progress on submit.
(function () {
  var topic = new URLSearchParams(window.location.search).get('topic');
  if (topic) {
    var radio = document.getElementById('t-' + topic);
    if (radio) radio.checked = true;
  }
  var form = document.querySelector('form.contact');
  if (!form) return;
  var button = form.querySelector('button[type="submit"]');
  var label = button ? button.textContent : '';
  form.addEventListener('submit', function () {
    if (button) {
      button.disabled = true;
      button.textContent = button.getAttribute('data-sending') || 'Sending…';
    }
  });
  // Coming back with the Back button: the page is shown again as it was left.
  window.addEventListener('pageshow', function (event) {
    if (!event.persisted || !button) return;
    button.disabled = false;
    button.textContent = label;
    if (window.turnstile && window.turnstile.reset) window.turnstile.reset();
  });
})();
