import { Clock } from "lucide-react";
import type { Offer } from "../api/contracts";
import { Food } from "../components/Brand";
export function DishPicture({ d }: { d: Offer }) {
  return (
    <div className="pic">
      <Food name={d.name} />
      <span>
        <Clock size={15} />
        {d.basket_eta_minutes} min
      </span>
    </div>
  );
}
