// What Atlas says while a spoken request is still being worked on, so a long research task doesn't sound like nothing
// is happening. On 26 Nov a research request ran for minutes in silence and looked as if Atlas had ignored it.

import type { Step } from "../api";

export const PROGRESS_AT_S = [20, 75, 180]; // say something at these ages, once each

const DOING: [RegExp, string][] = [
  [/^web_research|^web_search|^search/, "searching the web"],
  [/^fetch|^read_url|^web_read|^spider/, "reading the pages it found"],
  [/^flight|^travel/, "checking flights"],
  [/^stock|^finance|^price/, "checking prices"],
  [/^browser/, "working in the browser"],
  [/^fs_|^file|^pdf|^vault|^compare/, "going through your files"],
  [/^delegate/, "handing parts to the other agents"],
  [/^email/, "working on the email"],
];

function doing(steps: Step[]): string {
  for (let i = steps.length - 1; i >= 0; i--) {
    const s = steps[i];
    if (s.kind === "brain_wait") return "waiting for a free AI brain, then carrying on";
    if (s.kind === "tool") {
      const tool = String((s.payload as { tool?: string })?.tool ?? s.summary.split(" ")[0]);
      for (const [re, says] of DOING) if (re.test(tool)) return says;
      return "working through it";
    }
    if (s.kind === "plan") return "following the plan";
  }
  return "thinking it through";
}

/** The line to say now, or null. `told` is how many progress lines were already said for this task. */
export function progressLine(steps: Step[], ageS: number, told: number, who: string): string | null {
  if (told >= PROGRESS_AT_S.length || ageS < PROGRESS_AT_S[told]) return null;
  const what = doing(steps);
  return told === 0 ? `Still on it, ${who}. I'm ${what}.` : `Still going, ${who}. I'm ${what}. Say "stop" to cancel.`;
}
