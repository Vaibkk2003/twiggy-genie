"use client";
import { createContext, useContext } from "react";
import type { Dish, Preview } from "@/lib/types";

export interface Actions {
  busy: boolean;
  preview: Preview | null;     // the pending (confirmable) preview, if any
  confirmClicks: number;       // confirmations already given for it
  send: (message: string, voice?: boolean) => void; // voice: Genie answers in short spoken sentences
  confirm: () => void;
  addDish: (dish: Pick<Dish, "id" | "name">) => void;
  showOrders: () => void;
}

export const ActionsContext = createContext<Actions | null>(null);

export function useActions(): Actions {
  const a = useContext(ActionsContext);
  if (!a) throw new Error("ActionsContext missing");
  return a;
}
