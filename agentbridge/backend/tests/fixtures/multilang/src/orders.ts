import axios from "axios";
import { readFile as read } from "fs";
import { round } from "./util";

export class OrderService {
  constructor(private url: string) {}

  /** Charge and notify. */
  async processOrder(order: any): Promise<string> {
    if (!order.items || order.items.length === 0) {          // if + ||
      return "empty";
    }
    for (const item of order.items) {                          // for
      if (item.qty <= 0) throw new Error("bad qty");           // if
    }
    try {
      await axios.post(this.url, { total: round(order.total) });
    } catch (e) {                                              // catch
      return "failed";
    }
    return order.vip ? "vip" : "ok";                           // ternary
  }
}

export const runSync = async (ids: string[]) => {
  const res = await fetch("/api/sync");
  return ids.map((i) => (i ? i : res));                        // ternary in callback
};

export const trivial = () => 1;
