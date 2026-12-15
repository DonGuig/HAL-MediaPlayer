import { api, send } from "./api";
import { socket } from "./player.svelte";
import type { Band } from "./eq";

type EqStatus = { available: boolean; enabled: boolean; preamp: number; bands: Band[] };

// The player's EQ. Components change `preamp` and `bands`, then call `apply`.
class Eq {
  // Null until known. False when the player has no EQ filter
  available = $state<boolean | null>(null);
  enabled = $state(false);
  preamp = $state(0);
  bands = $state<Band[]>([]);

  #sending = false;
  // A change waiting for the previous request to end
  #waiting: { save: boolean } | null = null;
  // Between the first unsaved change (drag) and the one that saves it
  #editing = false;

  #set(status: EqStatus) {
    this.available = status.available;
    this.enabled = status.enabled;
    this.preamp = status.preamp;
    this.bands = status.bands;
  }

  refresh = async () => {
    const status = await api.get<EqStatus>("/getEq", { silent: true }).catch(() => null);
    if (status) this.#onStatus(status);
  };

  #onStatus = (status: EqStatus) => {
    // What's on screen is more recent
    if (this.#editing || this.#sending) return;
    this.#set(status);
  };

  async setEnabled(enabled: boolean) {
    this.enabled = enabled;
    if (!(await send(enabled ? "/eq_on" : "/eq_off"))) this.enabled = !enabled;
  }

  // Sends the current settings. save: false while dragging: heard, but not written to the SD card
  async apply(save = true) {
    this.#editing = !save;
    this.#waiting = { save };
    if (this.#sending) return;
    this.#sending = true;
    let ok = true;
    // One request at a time, always with the latest settings, so they can't arrive out of order
    while (this.#waiting) {
      const { save }: { save: boolean } = this.#waiting;
      this.#waiting = null;
      ok = await send("/setEq", { body: { preamp: this.preamp, bands: this.bands, save } });
    }
    this.#sending = false;
    if (!ok) this.refresh();
  }

  // Returns the function that stops watching
  watch() {
    this.refresh();
    socket.on("eq", this.#onStatus);
    socket.on("connect", this.refresh);
    return () => {
      socket.off("eq", this.#onStatus);
      socket.off("connect", this.refresh);
    };
  }
}

export const eq = new Eq();
