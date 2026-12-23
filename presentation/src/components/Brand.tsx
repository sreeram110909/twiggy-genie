import { Link } from "react-router";
import { useRef } from "react";
import { CookingPot, X } from "lucide-react";
import credits from "../food/credits.json";
import dm from "../design/dm-sans-license.txt?url";
import poppins from "../design/poppins-license.txt?url";
import chef from "../design/chef.svg";
import dosa from "../design/special-1.webp";
import idli from "../design/meal-0.webp";
export function Mark() {
  return <img src={chef} className="chef" alt="" />;
}
export function Brand() {
  return (
    <Link to="/" className="brand">
      <span className="logo">
        <svg
          aria-hidden
          viewBox="0 0 24 24"
          width="27"
          height="27"
          fill="none"
          stroke="currentColor"
          strokeWidth="2.05"
          strokeLinecap="round"
          strokeLinejoin="round"
        >
          <path d="M2 11Q4 20 12 20T22 11ZM9 22h6M8 8c-3-3 3-3 0-6M13 8c-3-3 3-3 0-6M18 8c-3-3 3-3 0-6" />
        </svg>
      </span>
      Twiggy Genie
    </Link>
  );
}
const photos = import.meta.glob("../food/*.webp", {
  eager: true,
  import: "default",
}) as Record<string, string>;
const families: Record<string, string> = {
  "Chole Bhature": "chole",
  "Pav Bhaji": "pav",
  "Hyderabadi Chicken Biryani": "hyderabadi",
  "Gulab Jamun": "gulab",
  "Lemon Rice": "lemon",
  "Rava Upma": "upma",
  Rasmalai: "rasmalai",
  "Bhel Puri": "bhel",
  "Pani Puri": "puri",
};
export function photo(name: string) {
  const dish = name.split(" (")[0];
  if (dish === "Mysore Masala Dosa" || dish === "Masala Dosa") return dosa;
  if (dish === "Idli Sambar" || dish === "Medu Vada") return idli;
  return photos[
    "../food/" +
      families[name.replace(/ \((Large|Special|Combo|Regular)\)$/, "")] +
      ".webp"
  ];
}
export function Food({ name }: { name: string }) {
  return photo(name) ? (
    <img
      className="food"
      src={photo(name)}
      loading="lazy"
      alt=""
      title="Representative photo"
    />
  ) : (
    <span className="food placeholder">
      <CookingPot aria-hidden />
    </span>
  );
}
export function Credits() {
  const ref = useRef<HTMLDialogElement>(null);
  return (
    <>
      <button className="link" onClick={() => ref.current?.showModal()}>
        Image credits
      </button>
      <dialog ref={ref} aria-label="Image credits">
        <button
          className="float-right"
          aria-label="Close"
          onClick={() => ref.current?.close()}
        >
          <X />
        </button>
        <h2>Image credits</h2>
        <p>
          Chef, dosa and idli photography from the supplied Twiggy kit.
          Additional representative food photography from Wikimedia Commons.
          Cropped and converted to WebP. Each adaptation retains its linked
          licence.
        </p>
        {credits.map((c) => (
          <p key={c.title}>
            <a href={c.source}>{c.title}</a> · {c.author} ·{" "}
            <a href={c.url}>{c.lic}</a>
          </p>
        ))}
        <a href={dm}>DM Sans font licence</a> ·{" "}
        <a href={poppins}>Poppins font licence</a>
      </dialog>
    </>
  );
}
