// Telegram's round video messages: square, small, a minute at most, H.264 with AAC. It takes nothing else as one.
import type { Attached } from "./data";

export const SIDE = 384;
export const LONGEST = 60;
/** The way to stop a conversion, by the name of its job. */
export const turning = new Map<string, () => void>();

/** Cuts a video to its middle square and its first minute. */
export async function turnRound(url: string, f: Attached, job: string, progress: (part: number) => void): Promise<ArrayBuffer> {
  let stopped = false; let stop = () => {};
  turning.set(job, () => { stopped = true; stop(); });
  let input: { dispose(): void } | undefined;
  try {
    const { ALL_FORMATS, BufferTarget, Conversion, CustomSource, Input, Mp4OutputFormat, Output } = await import("mediabunny");
    // The engine gives small files whole and large ones by the megabyte. What came last answers most of what is asked next.
    let got = { at: 0, bytes: new Uint8Array() };
    const read = async (start: number, end: number) => {
      const out = new Uint8Array(end - start);
      for (let at = start; at < end;) {
        let c = got;
        if (at < c.at || at >= c.at + c.bytes.length) {
          const r = await fetch(url, { headers: { Range: `bytes=${at}-` } });
          c = got = { at, bytes: new Uint8Array(await r.arrayBuffer()) };
          if (!r.ok || !c.bytes.length) throw new Error("the file is gone");
        }
        const part = c.bytes.subarray(at - c.at, end - c.at); out.set(part, at - start); at += part.length;
      }
      return out;
    };
    const from = new Input({ formats: ALL_FORMATS, source: new CustomSource({ getSize: () => f.size, read }) }); input = from;
    const target = new BufferTarget();
    const work = await Conversion.init({
      input: from, output: new Output({ format: new Mp4OutputFormat({ fastStart: "in-memory" }), target }), tracks: "primary", trim: { start: 0, end: Math.min(f.dur || LONGEST, LONGEST) }, tags: {}, showWarnings: false,
      video: { width: SIDE, height: SIDE, fit: "cover", codec: "avc", bitrate: 1_000_000, frameRate: 30, allowTransformationMetadata: false, forceTranscode: true },
      audio: { codec: "aac", bitrate: 96_000 /* the least Windows can do */, numberOfChannels: 1, sampleRate: 48000, forceTranscode: true },
    });
    const lost = work.discardedTracks.find((t) => t.reason !== "discarded_by_user" && (t.track.type === "video" || t.track.type === "audio"));
    if (lost || !work.isValid) throw `This computer can't convert the ${lost?.track.type === "audio" ? "sound of this video" : "video"} to a round message. Try it as an MP4 file.`;
    work.onProgress = progress; stop = () => void work.cancel();
    if (stopped) throw "Cancelled";
    await work.execute();
    return target.buffer!;
  } catch (e) {
    if (stopped) throw "Cancelled"; // the way a stopped upload ends too
    throw typeof e === "string" ? e : "This video couldn't be converted to a round message.";
  } finally { turning.delete(job); input?.dispose(); }
}
