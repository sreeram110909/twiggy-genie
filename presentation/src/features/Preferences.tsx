import { useState } from "react";
import type { Address, Preferences } from "../api/contracts";
import { amount } from "../lib/money";
export const diets: Record<string, string> = {
  veg: "Vegetarian",
  jain: "Jain",
  eggetarian: "Eggetarian",
  nonveg: "Non-veg",
};
export const menus: Record<string, string> = {
  ...diets,
  nonveg: "Veg + non-veg",
};
export const allergens = [
  "peanut",
  "tree_nut",
  "dairy",
  "gluten",
  "soy",
  "egg",
  "shellfish",
];
export const label = (s: string) =>
  s.replaceAll("_", " ").replace(/^./, (a) => a.toUpperCase());
const cities: Record<string, number[]> = {
  Bengaluru: [12.975, 77.558],
  Mumbai: [19.076, 72.878],
  Delhi: [28.614, 77.209],
  Hyderabad: [17.385, 78.487],
  Chennai: [13.083, 80.271],
  Pune: [18.52, 73.857],
};
export function addressData(form: FormData) {
  const city = String(form.get("city"));
  const custom = form.has("custom");
  const [latitude, longitude] = custom
    ? [Number(form.get("latitude")), Number(form.get("longitude"))]
    : cities[city];
  return {
    city,
    latitude,
    longitude,
    label: custom ? form.get("label") : "Sample home",
    address_text: custom ? form.get("address_text") : "Sample home, " + city,
  };
}
export function prefData(form: FormData) {
  return {
    diet: form.get("diet"),
    allergens: form.getAll("allergens"),
    budget: amount(String(form.get("budget") || "500")),
  };
}
export function Location({
  address,
  sampleOnly = false,
}: {
  address?: Address;
  sampleOnly?: boolean;
}) {
  const [advanced, setAdvanced] = useState(!!address);
  const [city, setCity] = useState(address?.city || "");
  return (
    <>
      <label>
        {sampleOnly ? "Sample delivery location" : "Delivery city"}
        <select
          name="city"
          required
          value={city}
          onChange={(e) => setCity(e.target.value)}
        >
          <option value="" disabled>
            Choose a city
          </option>
          {Object.keys(cities).map((s) => (
            <option key={s}>{s}</option>
          ))}
        </select>
      </label>
      {city && !advanced && !sampleOnly && (
        <p className="notice">Sample delivery location · {city}</p>
      )}
      {!sampleOnly && (
        <label className="check">
          <input
            type="checkbox"
            checked={advanced}
            name="custom"
            onChange={(e) => setAdvanced(e.target.checked)}
          />
          Advanced · enter address and coordinates
        </label>
      )}
      {advanced && (
        <>
          <label>
            Label
            <input
              name="label"
              required
              maxLength={64}
              defaultValue={address?.label}
            />
          </label>
          <label>
            Delivery address
            <input
              name="address_text"
              required
              maxLength={512}
              defaultValue={address?.address_text}
            />
          </label>
          <div className="flex gap-3" key={city}>
            {["latitude", "longitude"].map((n, i) => (
              <label key={n}>
                {label(n)}
                <input
                  required
                  name={n}
                  type="number"
                  min={i ? -180 : -90}
                  max={i ? 180 : 90}
                  step="0.0000001"
                  defaultValue={
                    address?.city === city
                      ? i
                        ? address.longitude
                        : address.latitude
                      : ""
                  }
                />
              </label>
            ))}
          </div>
        </>
      )}
    </>
  );
}
export function PreferencesFields({ profile, disabled }: { profile?: Preferences; disabled?: boolean }) {
  return (
    <>
      <fieldset disabled={disabled}>
        <legend>Dietary restrictions</legend>
        <div className="chips">
          {Object.entries(menus).map(([k, v]) => (
            <label key={k}>
              <input
                className="sr-only"
                type="radio"
                name="diet"
                value={k}
                required
                defaultChecked={profile?.diet === k}
              />
              {v}
            </label>
          ))}
        </div>
      </fieldset>
      <fieldset disabled={disabled}>
        <legend>Food allergens to exclude</legend>
        <div className="chips">
          {allergens.map((k) => (
            <label key={k}>
              <input
                type="checkbox"
                name="allergens"
                value={k}
                defaultChecked={profile?.allergens.includes(k)}
              />
              {label(k)}
            </label>
          ))}
        </div>
      </fieldset>
      <small>
        Check listed allergens. Cross-contact information is unavailable.
      </small>
      <label>
        Default budget (₹) · Optional
        <input
          type="number"
          min="0"
          step=".01"
          name="budget"
          disabled={disabled}
          placeholder="Default ₹500"
          inputMode="decimal"
          defaultValue={profile?.budget ?? ""}
        />
        <small>Leave blank to use ₹500. A lower order limit still applies.</small>
      </label>
    </>
  );
}
