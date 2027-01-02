/** Everything `js/omakase.js` puts on `window.Omakase`. */
type Style = 'studio' | 'signal' | 'grove' | 'atlas';
/** What a colour means, not what it looks like. */
type Tone = 'blue' | 'amber' | 'green' | 'red' | 'purple' | 'neutral';

interface Part { label: string; tone: Tone; value: number; /** One name per item, shown while one mark is one item. */ names?: string[] }
interface State { label: string; tone: Tone }
interface Person { name: string; initials?: string; tone?: Tone }

interface LoadData { states: State[]; rows: (Person & { /** One number per state. */ parts: number[]; total?: number; names?: (string[] | undefined)[] })[] }
interface BarsData { rows: (State & { value: number | null; before?: number | null })[]; total?: number; share?: boolean; beforeLabel?: string }
interface PetalsData { parts: Part[]; /** Which part the large figure is about, counted from 0. The last by default. */ headline?: number; caption?: string }
interface StripData { parts: Part[] }
interface RingData { value: number; total: number; label?: string; rest?: string; tone?: Tone }
interface ProgressData { rows: (Person & { value: number; total: number })[]; tone?: Tone }
interface SeriesData { /** Oldest first. The last value is now. null leaves a gap; below zero is drawn at zero. */ values: (number | null)[]; tone?: Tone; unit?: 'day' | 'week' | 'month' }

interface ChartData {
  load: LoadData; units: LoadData; bars: BarsData;
  petals: PetalsData; strip: StripData; ring: RingData; progress: ProgressData;
  trend: SeriesData; steps: SeriesData; weeks: SeriesData; days: SeriesData; spark: SeriesData;
}
interface Chart<T> {
  /** Says when one mark stands for several, for example "One block is 5.", or when a value is below zero. Empty otherwise. */
  readonly note: string;
  update(data: T): void;
  remove(): void;
}
interface OmakaseApi {
  version: string;
  styles: Style[];
  icons: string[];
  charts: (keyof ChartData)[];
  /** Sets the style and mode on an element. With 'auto' it follows the reader's setting until you call the function it returns. */
  theme(root: Element, style: Style, mode?: 'light' | 'dark' | 'auto'): () => void;
  /** Returns an icon as an SVG string. */
  icon(name: string, size?: number): string;
  /** Draws a chart inside an element, in the style around it. */
  chart<K extends keyof ChartData>(el: Element, type: K, data: ChartData[K]): Chart<ChartData[K]>;
  scale(max: number, most?: number): { step: number; steps: number; top: number };
}
declare const Omakase: OmakaseApi;
