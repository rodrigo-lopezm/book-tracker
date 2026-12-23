import type { BookFormat, LiteraryForm, ReadingStatus } from "../types/api";

export interface LibraryFilters {
  genre: string;
  minRating: number | null;
  author: string;
  format: BookFormat | "";
  literaryForm: LiteraryForm | "";
  status: ReadingStatus | "";
  shelf: string;
  lentOnly: boolean;
}

export const EMPTY_LIBRARY_FILTERS: LibraryFilters = {
  genre: "",
  minRating: null,
  author: "",
  format: "",
  literaryForm: "",
  status: "",
  shelf: "",
  lentOnly: false,
};

export function countActiveFilters(
  filters: LibraryFilters,
  showStatusFilter: boolean,
  hasSearchQuery: boolean,
): number {
  let count = 0;
  if (hasSearchQuery) count += 1;
  if (filters.genre) count += 1;
  if (filters.minRating !== null) count += 1;
  if (filters.author.trim()) count += 1;
  if (filters.format) count += 1;
  if (filters.literaryForm) count += 1;
  if (showStatusFilter && filters.status) count += 1;
  if (filters.shelf) count += 1;
  if (filters.lentOnly) count += 1;
  return count;
}
