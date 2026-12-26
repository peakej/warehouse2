import { labelText } from "./labels";
import { isCapitals, plainCase } from "./plain-case";

/**
 * Shows a code from the server ("PARTIALLY_RECEIVED") as words ("Partially
 * received"). The words are a label, so a company can reword or translate them;
 * the code itself never changes.
 */
export function sentenceCase(text: string): string;
export function sentenceCase(text: string | null | undefined): string | null | undefined;
export function sentenceCase(text: string | null | undefined): string | null | undefined {
  if (!text || !isCapitals(text)) return text;
  return labelText(`code.${text.toLowerCase()}`) ?? plainCase(text.replaceAll("_", " "));
}
