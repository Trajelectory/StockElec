/* Soumet le formulaire parent dès qu'un fichier est choisi (input[type=file])
   ou qu'un <select data-autosubmit> change. */
export function initAutoSubmit() {
  document.querySelectorAll("form[data-autosubmit] input[type=file]").forEach((input) => {
    input.addEventListener("change", () => { if (input.files.length) input.form.submit(); });
  });
  document.querySelectorAll("select[data-autosubmit]").forEach((sel) => {
    sel.addEventListener("change", () => sel.form && sel.form.submit());
  });
}
