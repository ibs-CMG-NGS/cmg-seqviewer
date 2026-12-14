// Help website only (mkdocs.yml extra_javascript): show an image named
// name@2x.png at half its pixel size, as the in-app F1 help does, so the
// screenshots stay sharp on high-DPI screens. Never wider than the page.
(function () {
  function fit(img) {
    var src = decodeURIComponent(img.getAttribute("src") || "");  // MkDocs writes @ as %40
    var m = /@(\d+(?:\.\d+)?)x\.[a-z]+$/i.exec(src);
    if (!m) return;
    var apply = function () {
      if (img.naturalWidth) {
        img.style.width = img.naturalWidth / parseFloat(m[1]) + "px";
        img.style.maxWidth = "100%";
      }
    };
    if (img.complete) apply(); else img.addEventListener("load", apply);
  }
  function run() {
    document.querySelectorAll("article img").forEach(fit);
  }
  if (typeof document$ !== "undefined") document$.subscribe(run);  // Material instant pages
  else document.addEventListener("DOMContentLoaded", run);
})();
