import { createCallType } from "./generated/sdk.gen";
import type { CreateCallTypeErrors } from "./generated/types.gen";

const fields = ["id", "name", "description", "durationMinutes"] as const;
const saveError = "Не удалось создать тип звонка. Попробуйте ещё раз.";

function enableCallTypeCreation(): void {
  const form = document.querySelector<HTMLFormElement>("#call-type-form");
  const fieldset = document.querySelector<HTMLFieldSetElement>("#call-type-fields");
  const status = document.querySelector<HTMLElement>("#call-type-status");
  const confirmation = document.querySelector<HTMLElement>("#call-type-created");
  const heading = document.querySelector<HTMLElement>("#call-type-created-heading");
  if (!form || !fieldset || !status || !confirmation || !heading) {
    return;
  }

  const showFieldErrors = (errors: CreateCallTypeErrors[400]["errors"] = {}) => {
    let firstInvalidField: HTMLElement | undefined;
    for (const name of fields) {
      const field = form.elements.namedItem(name);
      const hint = form.querySelector<HTMLElement>(`#${name}-error`);
      if (!(field instanceof HTMLElement) || !hint) {
        continue;
      }
      const message = errors[name] ?? "";
      field.setAttribute("aria-invalid", String(Boolean(message)));
      hint.textContent = message;
      hint.hidden = !message;
      if (message) {
        firstInvalidField ??= field;
      }
    }
    return firstInvalidField;
  };

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (fieldset.disabled) {
      return;
    }

    const submitted = new FormData(form);
    showFieldErrors();
    fieldset.disabled = true;
    status.textContent = "Сохраняем тип звонка…";
    let firstInvalidField: HTMLElement | undefined;

    try {
      const { data, error } = await createCallType({
        baseUrl: window.location.origin,
        headers: { "X-CSRFToken": String(submitted.get("csrfmiddlewaretoken") ?? "") },
        body: {
          id: String(submitted.get("id") ?? ""),
          name: String(submitted.get("name") ?? ""),
          description: String(submitted.get("description") ?? ""),
          durationMinutes: Number(submitted.get("durationMinutes")),
        },
      });
      if (data) {
        status.textContent = "";
        form.hidden = true;
        confirmation.hidden = false;
        heading.focus();
        return;
      }

      const errorDetails = typeof error === "object" ? error : undefined;
      firstInvalidField = showFieldErrors(errorDetails?.errors);
      status.textContent = firstInvalidField ? "" : errorDetails?.message || saveError;
    } catch {
      status.textContent = saveError;
    } finally {
      fieldset.disabled = false;
    }

    firstInvalidField?.focus();
  });
}

enableCallTypeCreation();
