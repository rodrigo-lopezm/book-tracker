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

export type ShelfColor = "sage" | "amber" | "terracotta" | "slate" | "plum" | "ocean";

export interface ShelfResponse {
  id: number;
  name: string;
  slug: string;
  color: ShelfColor | null;
  book_count: number;
  created_at: string | null;
}

export interface ShelvesListResponse {
  items: ShelfResponse[];
}

export interface CreateShelfRequest {
  name: string;
  color?: ShelfColor | null;
}

export interface PatchShelfRequest {
  name?: string;
  color?: ShelfColor | null;
}

export interface SetUserBookShelvesRequest {
  shelf_ids: number[];
}

export interface BookQuoteResponse {
  id: number;
  user_book_id: number;
  quote_text: string;
  page_number: number | null;
  chapter: string | null;
  note: string | null;
  created_at: string | null;
}

export interface BookQuotesListResponse {
  items: BookQuoteResponse[];
}

export interface CreateBookQuoteRequest {
  quote_text: string;
  page_number?: number | null;
  chapter?: string | null;
  note?: string | null;
}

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

export interface ReadingProgressResponse {
  session_count: number;
  latest_page: number | null;
  latest_chapter: string | null;
  total_pages_logged: number;
  total_minutes_logged: number;
  last_session_date: string | null;
  progress_percent: number | null;
}

export interface ReadingSessionResponse {
  id: number;
  user_book_id: number;
  session_date: string;
  pages_read: number | null;
  current_page: number | null;
  duration_minutes: number | null;
  current_chapter: string | null;
  notes: string | null;
  created_at: string | null;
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
  lent_to?: string | null;
  lent_date?: string | null;
  shelves?: ShelfResponse[];
  progress?: ReadingProgressResponse | null;
  has_user_override?: boolean;
}

export type ConsensusField =
  | "format"
  | "literary_form"
  | "language"
  | "genres"
  | "page_count"
  | "duration_minutes";

export interface CommunityFieldSuggestionResponse {
  field: ConsensusField;
  suggested_value: string | number | string[];
  support_count: number;
  total_votes: number;
}

export interface CommunitySuggestionsResponse {
  record_id: number;
  quorum: number;
  suggestions: CommunityFieldSuggestionResponse[];
}

export interface ReadingSessionsListResponse {
  items: ReadingSessionResponse[];
  progress: ReadingProgressResponse;
}

export interface ReadingSessionCreateResponse {
  session: ReadingSessionResponse;
  record: UserBookResponse;
}

export interface CreateReadingSessionRequest {
  session_date: string;
  pages_read?: number | null;
  current_page?: number | null;
  duration_minutes?: number | null;
  current_chapter?: string | null;
  notes?: string | null;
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
  shelf?: string;
  lent?: boolean;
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
  lent_to?: string | null;
  lent_date?: string | null;
}

export interface PatchUserBookRequest {
  status?: ReadingStatus;
  rating?: number | null;
  rereads?: number;
  notes?: string | null;
  read_date?: string | null;
  lent_to?: string | null;
  lent_date?: string | null;
}

export interface PatchBookEditionRequest {
  format?: BookFormat | null;
  language?: string | null;
  page_count?: number | null;
  duration_minutes?: number | null;
  publisher?: string | null;
  publish_date?: string | null;
  literary_form?: LiteraryForm | null;
  genres?: string[] | null;
  cover_url?: string | null;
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

export interface AnalyticsQueryParams {
  year?: number;
  top_n?: number;
  today?: string;
}

export interface AnalyticsKpisResponse {
  total_tracked_editions: number;
  distinct_works: number;
  completed_editions: number;
  completed_works: number;
  currently_reading: number;
  to_read: number;
  abandoned: number;
  total_rereads: number;
  total_reads_including_rereads: number;
  rated_count: number;
  /** Mean rating on the 0–10 half-star scale, or null if no books are rated. */
  average_rating: number | null;
  total_pages_read: number;
  total_audio_minutes: number;
}

export interface StatusCountResponse {
  status: ReadingStatus;
  count: number;
}

export interface RatingBucketResponse {
  rating: number;
  count: number;
}

export interface RankedEntityStatResponse {
  name: string;
  work_count: number;
  completed_work_count: number;
  average_rating: number | null;
}

export interface AnalyticsOverviewResponse {
  available_years: number[];
  selected_year: number | null;
  kpis: AnalyticsKpisResponse;
  status_breakdown: StatusCountResponse[];
  rating_distribution: RatingBucketResponse[];
  unrated_count: number;
  top_genres: RankedEntityStatResponse[];
  top_authors: RankedEntityStatResponse[];
}

export interface MonthlyPacePointResponse {
  month: string;
  completed_editions: number;
  pages_read: number;
  audio_minutes: number;
}

export interface YearlyPacePointResponse {
  year: number;
  completed_editions: number;
  completed_works: number;
  pages_read: number;
  audio_minutes: number;
  average_rating: number | null;
}

export interface FormatStatResponse {
  format: string;
  edition_count: number;
  completed_count: number;
  average_rating: number | null;
  pages_read: number;
  audio_minutes: number;
}

export interface LiteraryFormStatResponse {
  literary_form: string;
  work_count: number;
  completed_work_count: number;
  average_rating: number | null;
}

export interface LanguageStatResponse {
  language: string;
  edition_count: number;
  completed_count: number;
}

export interface RereadHighlightResponse {
  work_id: number | null;
  title: string;
  authors: string[];
  total_rereads: number;
  best_rating: number | null;
}

export interface GenreRatingInsightResponse {
  genre: string;
  work_count: number;
  rated_work_count: number;
  average_rating: number;
}

export interface SessionPacePointResponse {
  period: string;
  period_start: string;
  sessions_count: number;
  pages_read: number;
  duration_minutes: number;
  audio_minutes: number;
}

export interface ReadingStreakStatsResponse {
  current_streak_days: number;
  read_today: boolean;
  longest_streak_days: number;
  active_reading_days: number;
  total_sessions: number;
  total_pages_logged: number;
  total_minutes_logged: number;
  average_pages_per_active_day: number | null;
  last_session_date: string | null;
}

export interface ActiveBookProgressResponse {
  record_id: number;
  title: string;
  authors: string[];
  format: BookFormat | null;
  page_count: number | null;
  duration_minutes: number | null;
  progress: ReadingProgressResponse | null;
}

export interface AnalyticsAdvancedResponse {
  available_years: number[];
  selected_year: number | null;
  monthly_pace: MonthlyPacePointResponse[];
  undated_completed_count: number;
  year_only_completed_count: number;
  yearly_pace: YearlyPacePointResponse[];
  format_breakdown: FormatStatResponse[];
  literary_form_breakdown: LiteraryFormStatResponse[];
  language_breakdown: LanguageStatResponse[];
  reread_highlights: RereadHighlightResponse[];
  genre_rating_insights: GenreRatingInsightResponse[];
  session_activity: ReadingStreakStatsResponse;
  weekly_session_pace: SessionPacePointResponse[];
  monthly_session_pace: SessionPacePointResponse[];
  active_books: ActiveBookProgressResponse[];
}

export type OAuthProvider = "github" | "google";
export type UserRole = "user" | "admin";
export type UserTier = "free" | "pro" | "self_hosted";

export interface OAuthAccountResponse {
  provider: OAuthProvider;
  provider_email: string | null;
  linked_at: string | null;
}

export interface AuthUserResponse {
  id: string;
  email: string | null;
  username?: string | null;
  display_name: string | null;
  role: UserRole;
  tier: UserTier;
  has_password: boolean;
  oauth_accounts: OAuthAccountResponse[];
}

export interface CloudStatusResponse {
  official_cloud_mode: boolean;
  advanced_analytics_enabled: boolean;
  max_tracked_books: number | null;
  tracked_books_count: number | null;
  supporter_url: string | null;
}

export interface AuthMeResponse {
  auth_enabled: boolean;
  authenticated: boolean;
  local_auth_enabled?: boolean;
  allow_registration?: boolean;
  providers: OAuthProvider[];
  user: AuthUserResponse | null;
  cloud?: CloudStatusResponse;
}

export interface LocalRegisterRequest {
  username: string;
  password: string;
  email?: string | null;
  display_name?: string | null;
}

export interface LocalLoginRequest {
  identifier: string;
  password: string;
}

export interface ChangePasswordRequest {
  current_password?: string | null;
  new_password: string;
}

export interface OAuthLinkStartResponse {
  authorize_url: string;
}

export interface PatchUserProfileRequest {
  display_name: string | null;
}

export interface DeleteAccountRequest {
  confirm: "DELETE";
}

export interface EditionOverrideExportResponse {
  book_id: number;
  format: BookFormat | null;
  language: string | null;
  page_count: number | null;
  duration_minutes: number | null;
  publisher: string | null;
  publish_date: string | null;
  cover_url: string | null;
  literary_form: LiteraryForm | null;
  genres: string[] | null;
  updated_at: string | null;
}

export interface UserBookExportItemResponse {
  record: UserBookResponse;
  sessions: ReadingSessionResponse[];
  quotes?: BookQuoteResponse[];
}

export type GoalMetricName = "books" | "pages" | "listening_minutes";

export type GoalPaceStatus =
  | "completed"
  | "ahead"
  | "on_track"
  | "behind"
  | "not_started"
  | "missed";

export interface ReadingGoalResponse {
  year: number;
  target_books: number | null;
  target_pages: number | null;
  target_listening_minutes: number | null;
  created_at: string | null;
  updated_at: string | null;
}

export interface GoalMetricProgressResponse {
  metric: GoalMetricName;
  target: number;
  actual: number;
  remaining: number;
  percent_complete: number;
  bar_percent: number;
  pace_status: GoalPaceStatus;
  expected_to_date: number | null;
  pace_delta: number | null;
  needed_per_day: number | null;
  needed_per_week: number | null;
}

export interface AnnualGoalProgressResponse {
  year: number;
  has_goal: boolean;
  goal: ReadingGoalResponse | null;
  actual_books: number;
  actual_pages: number;
  actual_listening_minutes: number;
  days_elapsed: number;
  days_in_year: number;
  days_remaining: number;
  books: GoalMetricProgressResponse | null;
  pages: GoalMetricProgressResponse | null;
  listening_minutes: GoalMetricProgressResponse | null;
}

export interface ReadingGoalsListResponse {
  items: AnnualGoalProgressResponse[];
}

export interface UpsertReadingGoalRequest {
  target_books?: number | null;
  target_pages?: number | null;
  target_listening_minutes?: number | null;
}

export interface ReadingGoalExportResponse {
  year: number;
  target_books: number | null;
  target_pages: number | null;
  target_listening_minutes: number | null;
  created_at: string | null;
  updated_at: string | null;
}

export interface UserDataExportResponse {
  exported_at: string;
  schema_version: string;
  profile: AuthUserResponse;
  books: UserBookExportItemResponse[];
  edition_overrides: EditionOverrideExportResponse[];
  reading_goals?: ReadingGoalExportResponse[];
  shelves?: ShelfResponse[];
}

export type CsvSourceFormat = "goodreads" | "storygraph" | "leafline" | "generic";

export interface CsvImportPreviewRow {
  row_number: number;
  title: string;
  authors: string[];
  isbn: string | null;
  status: ReadingStatus;
  rating: number | null;
  read_date: string | null;
  is_duplicate: boolean;
  warnings: string[];
}

export interface CsvRowIssueResponse {
  row_number: number;
  title: string | null;
  reason: string;
}

export interface CsvImportPreviewResponse {
  detected_format: CsvSourceFormat;
  total_rows: number;
  ready_to_import: number;
  duplicate_count: number;
  invalid_count: number;
  missing_isbn_count: number;
  ignored_custom_shelves_count: number;
  sample_rows: CsvImportPreviewRow[];
  invalid_rows: CsvRowIssueResponse[];
  cloud_max_books: number | null;
  cloud_remaining_slots: number | null;
}

export interface CsvImportRequest {
  csv_text: string;
  update_existing: boolean;
}

export interface CsvImportResponse {
  detected_format: CsvSourceFormat;
  imported_count: number;
  updated_count: number;
  skipped_duplicates_count: number;
  skipped_quota_count: number;
  invalid_count: number;
  enrichable_record_ids: number[];
  warnings: string[];
}

export interface CsvEnrichRequest {
  record_ids: number[];
}

export interface CsvEnrichResponse {
  processed_count: number;
  enriched_count: number;
  not_found_count: number;
  provider_unavailable: boolean;
  provider_error: string | null;
}

export interface JsonBackupPreviewEntry {
  entry_index: number;
  title: string;
  authors: string[];
  isbn: string | null;
  status: ReadingStatus;
  rating: number | null;
  read_date: string | null;
  session_count: number;
  has_user_override: boolean;
  is_duplicate: boolean;
  warnings: string[];
}

export interface JsonBackupIssueResponse {
  entry_index: number;
  title: string | null;
  reason: string;
}

export interface JsonBackupPreviewResponse {
  schema_version: string;
  exported_at: string | null;
  total_books: number;
  ready_to_import: number;
  duplicate_count: number;
  invalid_count: number;
  total_sessions: number;
  overrides_count: number;
  total_goals?: number;
  existing_goals_count?: number;
  total_shelves?: number;
  total_quotes?: number;
  sample_entries: JsonBackupPreviewEntry[];
  invalid_entries: JsonBackupIssueResponse[];
  cloud_max_books: number | null;
  cloud_remaining_slots: number | null;
}

export interface JsonBackupRestoreRequest {
  json_text: string;
  update_existing: boolean;
}

export interface JsonBackupRestoreResponse {
  schema_version: string;
  imported_books_count: number;
  updated_books_count: number;
  skipped_duplicates_count: number;
  skipped_quota_count: number;
  invalid_count: number;
  sessions_restored_count: number;
  sessions_skipped_count: number;
  overrides_restored_count: number;
  goals_restored_count?: number;
  goals_skipped_count?: number;
  shelves_restored_count?: number;
  quotes_restored_count?: number;
  quotes_skipped_count?: number;
  warnings: string[];
}

export type UpdateCheckStatus = "up_to_date" | "update_available" | "disabled" | "unavailable";

export interface UpdateStatusResponse {
  current_version: string;
  latest_version: string | null;
  update_available: boolean;
  check_enabled: boolean;
  status: UpdateCheckStatus;
  release_url: string | null;
  published_at: string | null;
  checked_at: string | null;
  can_trigger_update: boolean;
  error_message: string | null;
}

export interface UpdateApplyResponse {
  triggered: boolean;
  message: string;
}
