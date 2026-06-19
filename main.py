import mido
import time
import asyncio

mido.set_backend("mido.backends.rtmidi")

COLOR_SEQUENCES = [
    [0x05, 0x09, 0x0d, 0x11, 0x19, 0x21, 0x29, 0x31, 0x39],
    [0x06, 0x0A, 0x0E, 0x12, 0x1A, 0x22, 0x2A, 0x32, 0x3A],
    [0x07, 0x0B, 0x0F, 0x13, 0x1B, 0x23, 0x2B, 0x33, 0x3B],
]

active_tasks = {}
active_states = {}

async def color_fade(hw_out, note):
    state = {"pressed": True, "seq_idx": 0, "color_step": 0, "changes_in_current_seq": 0}
    active_states[note] = state

    try:
        while state["seq_idx"] < 3:
            current_seq = COLOR_SEQUENCES[state["seq_idx"]]
            velocity = current_seq[state["color_step"] % len(current_seq)]

            if hw_out:
                msg = mido.Message("note_on", channel=5, note=note, velocity=velocity)
                hw_out.send(msg)

            await asyncio.sleep(0.04)
            state["color_step"] += 1

            if not state["pressed"]:
                state["changes_in_current_seq"] += 1
                if state["changes_in_current_seq"] >= 2:
                    state["seq_idx"] += 1
                    state["changes_in_current_seq"] = 0

        if hw_out:
            hw_out.send(mido.Message("note_on", channel=5, note=note, velocity=0))
    except asyncio.CancelledError:
        # Stop immediately if cancelled by a new press
        pass
    finally:
        # Only cleanup if this specific task is the one currently in the dictionary
        if active_states.get(note) == state:
            active_states.pop(note, None)
            active_tasks.pop(note, None)

def find_launchpad_names():
    lp_in = next(
        (n for n in mido.get_input_names() if "Launchpad MK2" in n and "MIDI 2" not in n),
        None,
    )
    lp_out = next(
        (n for n in mido.get_output_names() if "Launchpad MK2" in n and "MIDI 2" not in n),
        None,
    )
    return lp_in, lp_out

async def main():
    virt_to_daw = mido.open_output("Launchpad MK2 MIDI 2", virtual=True)
    virt_from_daw = mido.open_input("Launchpad MK2 MIDI 2", virtual=True)

    hw_in = None
    hw_out = None
    loop = asyncio.get_running_loop()

    print("Middleware active. Waiting for hardware Launchpad MK2...")

    try:
        while True:
            lp_in_name, lp_out_name = find_launchpad_names()

            if lp_in_name and lp_out_name and hw_in is None:
                try:
                    hw_in = mido.open_input(lp_in_name)
                    hw_out = mido.open_output(lp_out_name)

                    def hw_to_virt_callback(msg):
                        virt_to_daw.send(msg)

                        if msg.type == "note_on":
                            if msg.velocity > 0:
                                # Cancel existing future if it exists
                                future = active_tasks.get(msg.note)
                                if future and not future.done():
                                    future.cancel()
                                
                                # Start new sequence
                                new_future = asyncio.run_coroutine_threadsafe(
                                    color_fade(hw_out, msg.note), loop
                                )
                                active_tasks[msg.note] = new_future
                            else:
                                if msg.note in active_states:
                                    active_states[msg.note]["pressed"] = False

                    def virt_to_hw_callback(msg):
                        if hw_out:
                            try:
                                hw_out.send(msg)
                            except Exception:
                                pass

                    hw_in.callback = hw_to_virt_callback
                    virt_from_daw.callback = virt_to_hw_callback
                    print(f"Connected to {lp_in_name}")
                except Exception as e:
                    print(f"Connection failed: {e}")
                    hw_in = hw_out = None

            elif hw_in is not None:
                if lp_in_name not in mido.get_input_names():
                    print("Launchpad disconnected. Waiting for reconnection...")
                    hw_in.close()
                    hw_out.close()
                    hw_in = hw_out = None
                    virt_from_daw.callback = None

            await asyncio.sleep(1)

    except KeyboardInterrupt:
        print("\nExiting...")
    finally:
        if hw_in:
            hw_in.close()
        if hw_out:
            hw_out.close()
        virt_to_daw.close()
        virt_from_daw.close()

if __name__ == "__main__":
    asyncio.run(main())
