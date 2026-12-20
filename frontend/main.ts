import { createBooking, getAvailability, listCallTypes } from "./generated/sdk.gen";
import type { AvailabilityDay, CallType, CatalogCallType } from "./generated/types.gen";

const form = document.querySelector<HTMLFormElement>("#booking-form");
if (form) {
  void enableBooking(form);
}

async function enableBooking(form: HTMLFormElement): Promise<void> {
  const catalog = form.querySelector<HTMLUListElement>("#call-type-catalog");
  const callType = form.querySelector<HTMLSelectElement>("#call-type");
  const date = form.querySelector<HTMLSelectElement>("#booking-date");
  const startTime = form.querySelector<HTMLSelectElement>("#booking-time");
  const bookingFields = form.querySelector<HTMLFieldSetElement>("#booking-fields");
  const guestFields = form.querySelector<HTMLFieldSetElement>("#guest-fields");
  const summary = form.querySelector<HTMLElement>("#booking-summary");
  const status = form.querySelector<HTMLElement>("#booking-status");
  const retryAvailability = form.querySelector<HTMLButtonElement>("#retry-availability");
  const calendarZone = document.querySelector<HTMLElement>("#calendar-zone");
  const confirmation = document.querySelector<HTMLElement>("#booking-confirmation");
  const confirmationHeading = document.querySelector<HTMLElement>("#confirmation-heading");
  const confirmationDetails = document.querySelector<HTMLElement>("#confirmation-details");

  if (
    !catalog ||
    !callType ||
    !date ||
    !startTime ||
    !bookingFields ||
    !guestFields ||
    !summary ||
    !status ||
    !retryAvailability ||
    !calendarZone ||
    !confirmation ||
    !confirmationHeading ||
    !confirmationDetails
  ) {
    return;
  }

  const baseUrl = window.location.origin;
  const requestOptions = { baseUrl, throwOnError: true } as const;

  try {
    const { data } = await listCallTypes({ ...requestOptions, cache: "no-store" });
    calendarZone.textContent = data.timeZone;
    showCallTypes(catalog, callType, data.callTypes);
    status.textContent = data.callTypes.length ? "" : "Типы звонков недоступны.";

    const dateFormat = { weekday: "short", day: "numeric", month: "long" } as const;
    const dateFormatter = new Intl.DateTimeFormat("ru-RU", { ...dateFormat, timeZone: "UTC" });
    const timeFormat = { hour: "2-digit", minute: "2-digit" } as const;
    const timeFormatter = new Intl.DateTimeFormat("ru-RU", {
      ...timeFormat,
      timeZone: data.timeZone,
    });
    const timeWithOffset = new Intl.DateTimeFormat("ru-RU", {
      ...timeFormat,
      timeZone: data.timeZone,
      timeZoneName: "shortOffset",
    });
    let days: AvailabilityDay[] = [];
    let availabilityRequest: AbortController | undefined;

    const updateStartTimes = () => {
      const times = days.find((day) => day.date === date.value)?.startTimes ?? [];
      const labels = times.map((instant) => timeFormatter.format(new Date(instant)));
      updateOptions(
        startTime,
        times.map((instant, index) => {
          const label = labels[index];
          // When clocks move back, the UTC offset distinguishes repeated local times.
          const repeated = labels.indexOf(label) !== labels.lastIndexOf(label);
          return new Option(repeated ? timeWithOffset.format(new Date(instant)) : label, instant);
        }),
      );
      guestFields.hidden = guestFields.disabled = true;
    };

    date.addEventListener("change", () => {
      updateStartTimes();
      status.textContent = "";
    });

    startTime.addEventListener("change", () => {
      const type = data.callTypes.find(({ id }) => id === callType.value);
      const selectedTime = startTime.selectedOptions[0];
      if (!type || !selectedTime?.value) {
        return;
      }
      summary.textContent = bookingDetails(
        type,
        date.selectedOptions[0].text,
        selectedTime.text,
        data.timeZone,
      );
      guestFields.hidden = guestFields.disabled = false;
      status.textContent = "";
    });

    const loadAvailability = async (preferredDate = "", bookingError = "") => {
      retryAvailability.hidden = true;
      availabilityRequest?.abort();
      const request = new AbortController();
      availabilityRequest = request;
      days = [];
      updateOptions(date, []);
      updateOptions(startTime, []);
      guestFields.hidden = guestFields.disabled = true;
      status.textContent = bookingError || "Проверяем доступное время…";

      try {
        const { data: availability } = await getAvailability({
          ...requestOptions,
          query: { callTypeId: callType.value },
          cache: "no-store",
          signal: request.signal,
        });
        if (request.signal.aborted) {
          return;
        }
        days = availability.days;
        updateOptions(
          date,
          days.map((day) => new Option(dateFormatter.format(new Date(day.date)), day.date)),
        );
        if (days.some((day) => day.date === preferredDate)) {
          date.value = preferredDate;
          updateStartTimes();
        }
        status.textContent = days.length
          ? bookingError
          : `${bookingError} На весь период записи свободного времени нет.`.trim();
      } catch {
        if (!request.signal.aborted) {
          status.textContent = `${bookingError} Не удалось загрузить доступное время.`.trim();
          retryAvailability.onclick = () => void loadAvailability(preferredDate, bookingError);
          retryAvailability.hidden = false;
        }
      }
    };

    callType.addEventListener("change", () => void loadAvailability());

    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      if (bookingFields.disabled || guestFields.disabled) {
        return;
      }

      const fields = new FormData(form);
      bookingFields.disabled = true;
      status.textContent = "Сохраняем бронирование…";

      try {
        const {
          data: saved,
          error,
          response,
        } = await createBooking({
          baseUrl,
          headers: { "X-CSRFToken": String(fields.get("csrfmiddlewaretoken") ?? "") },
          body: {
            callTypeId: callType.value,
            startsAt: startTime.value,
            name: String(fields.get("name") ?? ""),
            email: String(fields.get("email") ?? ""),
          },
        });
        if (saved) {
          const startsAt = new Date(saved.startsAt);
          const endsAt = new Date(saved.endsAt);
          const timeZone = saved.timeZone;
          const savedDate = new Intl.DateTimeFormat("ru-RU", { ...dateFormat, timeZone });
          const savedTime = new Intl.DateTimeFormat("ru-RU", { ...timeFormat, timeZone });
          const savedTimeWithOffset = new Intl.DateTimeFormat("ru-RU", {
            ...timeFormat,
            timeZone,
            timeZoneName: "shortOffset",
          });
          const offset = (instant: Date) =>
            savedTimeWithOffset.formatToParts(instant).find(({ type }) => type === "timeZoneName")
              ?.value;
          const interval =
            offset(startsAt) === offset(endsAt)
              ? `${savedTime.format(startsAt)}–${savedTimeWithOffset.format(endsAt)}`
              : `${savedTimeWithOffset.format(startsAt)} – ${savedTimeWithOffset.format(endsAt)}`;
          confirmationDetails.textContent = bookingDetails(
            saved.callType,
            savedDate.format(startsAt),
            interval,
            timeZone,
          );
          calendarZone.textContent = timeZone;
          form.hidden = true;
          confirmation.hidden = false;
          confirmationHeading.focus();
          return;
        }

        if (error && typeof error === "object" && typeof error.message === "string") {
          const startInPast = "code" in error && error.code === "start_in_past";
          if (response?.status === 409 || startInPast) {
            await loadAvailability(date.value, error.message);
            return;
          }
          const fieldErrors = "errors" in error ? Object.values(error.errors ?? {}) : [];
          status.textContent = fieldErrors.join(" ") || error.message;
        } else {
          status.textContent = "Не удалось сохранить бронирование. Попробуйте ещё раз.";
        }
      } catch {
        status.textContent = "Не удалось сохранить бронирование. Попробуйте ещё раз.";
      } finally {
        bookingFields.disabled = false;
      }
    });
  } catch {
    callType.disabled = true;
    status.textContent = "Не удалось загрузить типы звонков. Обновите страницу.";
  }
}

function showCallTypes(
  catalog: HTMLUListElement,
  select: HTMLSelectElement,
  types: CatalogCallType[],
): void {
  const choices = types.map((type) => {
    const duration = ` · ${type.durationMinutes} мин`;
    return { type, duration, label: type.name + duration };
  });
  const labelCounts = new Map<string, number>();
  for (const { label } of choices) {
    labelCounts.set(label, (labelCounts.get(label) ?? 0) + 1);
  }

  const entries: HTMLLIElement[] = [];
  const options: HTMLOptionElement[] = [];
  for (const { type, duration, label } of choices) {
    const identifier = (labelCounts.get(label) ?? 0) > 1 ? ` (${type.id})` : "";
    entries.push(callTypeEntry(type, duration + identifier));
    options.push(new Option(label + identifier, type.id));
  }
  catalog.replaceChildren(...entries);
  catalog.hidden = entries.length === 0;
  updateOptions(select, options);
}

function callTypeEntry(type: CatalogCallType, titleSuffix: string): HTMLLIElement {
  const entry = document.createElement("li");
  const title = document.createElement("p");
  const name = document.createElement("strong");
  name.textContent = type.name;
  title.append(name, titleSuffix);
  entry.append(title);

  if (type.description) {
    const description = document.createElement("p");
    description.textContent = type.description;
    entry.append(description);
  }
  return entry;
}

function bookingDetails(type: CallType, date: string, time: string, timeZone: string): string {
  return `${type.name} · ${date} · ${time} · ${type.durationMinutes} мин · ${timeZone}`;
}

function updateOptions(select: HTMLSelectElement, options: HTMLOptionElement[]): void {
  const placeholder = select.options[0];
  select.replaceChildren(placeholder, ...options);
  select.value = placeholder.value;
  select.disabled = options.length === 0;
}
