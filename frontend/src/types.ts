export interface WordTiming {
  text: string;
  start: number;
  end: number;
}

export interface KaraokeLine {
  words: WordTiming[];
  singer: "both" | "male" | "female";
}

export interface StyleOptions {
  font_name: string;
  font_size: number;
  color_both: string;
  color_male: string;
  color_female: string;
  color_inactive: string;
  color_outline: string;
  outline_width: number;
  lead_in: number;
}

export interface ProgressEvent {
  channel: string;
  stage: string;
  percent: number;
  message: string;
  status: "running" | "completed" | "failed";
  semitones?: number;
  beat_url?: string;
  vocals_url?: string;
}

declare global {
  interface Window {
    xqApi?: {
      getBackendUrl: () => Promise<string>;
      openExternal: (url: string) => Promise<void>;
    };
  }
}
