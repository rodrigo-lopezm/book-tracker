export type ReadingStatus = "to_read" | "reading" | "completed" | "abandoned";

export type LiteraryForm =
  | "novel"
  | "short_stories"
  | "poetry"
  | "essay"
  | "drama"
  | "graphic_novel"
  | "biography"
  | "non_fiction"
  | "other";

export type BookFormat = "paperback" | "hardcover" | "ebook" | "audiobook" | "other";

export type CatalogSource = "open_library" | "google_books" | "manual";

export type UserBookSortField =
  | "title"
  | "author"
  | "rating"
  | "status"
  | "read_date"
  | "publish_date"
  | "rereads"
  | "created_at";

export type SortDirection = "asc" | "desc";

export interface HealthResponse {
  status: "ok";
}

export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}

export interface BookResponse {
  isbn: string | null;
  title: string;
  authors: string[];
  genres: string[] | null;
  publish_date: string | null;
  work_id: string | null;
  cover_url: string | null;
  literary_form: LiteraryForm | null;
  format: BookFormat | null;
  page_count: number | null;
  duration_minutes: number | null;
  language: string | null;
  publisher: string | null;
  source: CatalogSource;
  created_by_user_id: string | null;
}

export interface UserBookResponse {
  id: number;
  user_id: string;
  book: BookResponse;
  status: ReadingStatus;
  /** Integer 0–10 half-star scale (0 = 0★, 1 = 0.5★, ..., 10 = 5.0★) or null when unrated. */
  rating: number | null;
  rereads: number;
  notes: string | null;
  read_date: string | null;
}

export interface BookLookupResponse {
  book: BookResponse;
  in_local_catalog: boolean;
  already_tracked: boolean;
  existing_record: UserBookResponse | null;
}

export interface WorkResponse {
  id: number;
  canonical_title: string;
  authors: string[];
  genres: string[];
  first_publish_date: string | null;
  external_key: string | null;
  match_key: string;
  literary_form: LiteraryForm | null;
}

export interface WorkRankingResponse {
  work: WorkResponse;
  edition_count: number;
  tracked_editions: number;
  /** Highest tracked rating on the 0–10 half-star scale, or null if unrated. */
  best_rating: number | null;
  /** Mean tracked rating on the 0–10 half-star scale, or null if unrated. */
  average_rating: number | null;
  total_rereads: number;
  isbns: string[];
}

export interface PaginationParams {
  limit?: number;
  offset?: number;
}

export interface ListBooksParams extends PaginationParams {
  q?: string;
  title?: string;
  author?: string;
  genre?: string;
  status?: ReadingStatus;
  min_rating?: number;
  language?: string;
  literary_form?: LiteraryForm;
  format?: BookFormat;
  sort_by?: UserBookSortField;
  sort_dir?: SortDirection;
}

export interface ListWorksParams extends PaginationParams {
  q?: string;
}

export interface UpdateUserBookRequest {
  status: ReadingStatus;
  rating?: number | null;
  rereads?: number;
  notes?: string | null;
  read_date?: string | null;
}

export interface PatchUserBookRequest {
  status?: ReadingStatus;
  rating?: number | null;
  rereads?: number;
  notes?: string | null;
  read_date?: string | null;
}

export interface TrackBookRequest extends Partial<UpdateUserBookRequest> {
  isbn?: string | null;
  title?: string | null;
  authors?: string[] | null;
  genres?: string[] | null;
  publish_date?: string | null;
  literary_form?: LiteraryForm | null;
  format?: BookFormat | null;
  page_count?: number | null;
  duration_minutes?: number | null;
  language?: string | null;
  publisher?: string | null;
  cover_url?: string | null;
}

export interface LinkEditionWorkRequest {
  work_id: number;
}

export interface MergeWorksRequest {
  source_work_id: number;
  target_work_id: number;
}
