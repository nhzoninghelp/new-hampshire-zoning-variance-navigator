// Copy buttons: <button data-copy="element-id"> copies that element's text.
(function () {
  document.querySelectorAll('button[data-copy]').forEach(function (button) {
    var label = button.textContent;
    var copied = button.getAttribute('data-copied') || 'Copied ✓';
    button.addEventListener('click', function () {
      var source = document.getElementById(button.getAttribute('data-copy'));
      if (!source) return;
      var text = source.textContent.replace(/\s+/g, ' ').trim();
      var done = function () {
        button.textContent = copied;
        setTimeout(function () {
          button.textContent = label;
        }, 2000);
      };
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(done, function () {
          window.getSelection().selectAllChildren(source);
        });
      } else {
        window.getSelection().selectAllChildren(source);
      }
    });
  });
})();

// Phone menu (details.menu): close it after a link is chosen (links to a section of the same page
// would otherwise leave it open over the content) and on Escape.
(function () {
  var menu = document.querySelector('nav.site details.menu');
  if (!menu) return;
  menu.querySelectorAll('a').forEach(function (link) {
    link.addEventListener('click', function () {
      menu.open = false;
    });
  });
  document.addEventListener('keydown', function (event) {
    if (event.key === 'Escape' && menu.open) {
      menu.open = false;
      menu.querySelector('summary').focus();
    }
  });
})();
