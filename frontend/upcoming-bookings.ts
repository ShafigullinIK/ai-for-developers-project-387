import { listUpcomingBookings } from "./generated/sdk.gen";

async function showUpcomingBookings(): Promise<void> {
  const zone = document.querySelector<HTMLElement>("#upcoming-calendar-zone");
  const status = document.querySelector<HTMLElement>("#upcoming-bookings-status");
  const list = document.querySelector<HTMLOListElement>("#upcoming-bookings");
  const dateInput = document.querySelector<HTMLInputElement>("#upcoming-booking-date");
  const reset = document.querySelector<HTMLButtonElement>("#upcoming-bookings-reset");
  if (!zone || !status || !list || !dateInput || !reset) {
    return;
  }

  try {
    const {
      data: { timeZone, bookings },
    } = await listUpcomingBookings({ baseUrl: window.location.origin, throwOnError: true });

    const date = new Intl.DateTimeFormat("ru-RU", {
      day: "numeric",
      month: "long",
      year: "numeric",
      timeZone,
    });
    const time = new Intl.DateTimeFormat("ru-RU", {
      hour: "2-digit",
      minute: "2-digit",
      timeZone,
    });
    const calendarDay = new Intl.DateTimeFormat("en-CA", {
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      timeZone,
    });

    const bookingDay = (startsAt: string) => {
      const parts = calendarDay.formatToParts(new Date(startsAt));
      const part = (type: string) => parts.find(({ type: current }) => current === type)?.value;
      return `${part("year")}-${part("month")}-${part("day")}`;
    };

    const render = () => {
      const selectedDay = dateInput.value;
      const visibleBookings = selectedDay
        ? bookings.filter((booking) => bookingDay(booking.startsAt) === selectedDay)
        : bookings;

      const items = document.createDocumentFragment();
      for (const booking of visibleBookings) {
        const start = new Date(booking.startsAt);
        const end = new Date(booking.endsAt);
        const startDate = date.format(start);
        const endDate = date.format(end);
        const startTime = time.format(start);
        const endTime = time.format(end);
        const interval =
          startDate === endDate
            ? `${startDate} · ${startTime}–${endTime}`
            : `${startDate}, ${startTime} – ${endDate}, ${endTime}`;

        const item = document.createElement("li");
        item.textContent = [
          interval,
          booking.callType.name ?? booking.callType.id,
          booking.guestName ?? "Имя не указано",
          booking.guestEmail ?? "Email не указан",
        ].join(" · ");
        items.append(item);
      }

      list.replaceChildren(items);
      list.hidden = visibleBookings.length === 0;
      if (bookings.length === 0) {
        status.textContent = "Предстоящих встреч пока нет";
      } else if (visibleBookings.length === 0) {
        status.textContent = "На выбранную дату встреч нет";
      } else {
        status.textContent = "";
      }
    };

    dateInput.addEventListener("input", render);
    dateInput.addEventListener("change", render);
    reset.addEventListener("click", () => {
      dateInput.value = "";
      render();
    });

    zone.textContent = `Время календаря — ${timeZone}`;
    zone.hidden = false;
    render();
    dateInput.disabled = false;
    reset.disabled = false;
  } catch {
    status.textContent = "Не удалось загрузить предстоящие встречи.";
  }
}

void showUpcomingBookings();
