/** 学生端数据结构。 */

export interface StudentMe {
  id: string
  student_no: string
  name: string
  phone: string
  email: string
  gender: string
  class_name: string
  room_no: string
  bed_no: string
  campus_id: string
  department_name: string
  major_name: string
  dorm_name: string
  must_change_password: boolean
  checkin_status: string
  progress_percent: number
  school?: {
    id: string
    name: string
    short_name: string
    theme_color: string
  }
}

export interface FormFieldSpec {
  key: string
  label: string
  type: string
  required: boolean
  options?: string[]
  placeholder?: string
}

export interface MaterialSpec {
  key: string
  label: string
  accept: string
  max_count: number
  required: boolean
}

export interface ProgressItem {
  node_id: string
  code: string
  name: string
  node_type: string
  description: string
  icon: string
  order_no: number
  status: string
  is_required: boolean
  need_verify: boolean
  verifier_role: string
  checkin_point_name: string
  estimated_minutes: number
  blocked_by: string[]
  blocked_by_codes?: string[]
  can_submit: boolean
  submitted_at: string | null
  verified_at: string | null
  reject_reason: string
  material_count: number
  form_data: Record<string, unknown>
  form_fields: FormFieldSpec[]
  required_materials: MaterialSpec[]
  config: Record<string, unknown>
}

export interface PayOrder {
  out_trade_no: string
  /** 全额减免时后端直接完成节点，不生成真实订单 */
  exempted?: boolean
  node_id: string | null
  amount_fen: number
  amount_yuan: string
  channel: string
  status: string
  subject: string
  transaction_id: string
  paid_at: string | null
  created_at: string
}

export interface FeeItemBrief {
  id: string
  name: string
  amount_fen: number
  amount_yuan: string
  major_id: string | null
  room_type: string
  exempt_for_aid: boolean
}

export interface FeeQuote {
  node_id: string
  amount_fen: number
  amount_yuan: string
  exempted: boolean
  items: FeeItemBrief[]
}

export interface ProgressOverview {
  template_id: string | null
  template_name: string
  percent: number
  completed: number
  total: number
  current_node_id: string | null
  items: ProgressItem[]
}

export interface NoticeBrief {
  id: string
  title: string
  summary: string
  notice_type: string
  is_top: boolean
  published_at: string
}

export interface HomeData {
  student: Record<string, unknown>
  school: Record<string, string>
  campus: Record<string, unknown>
  progress: ProgressOverview | null
  notices: NoticeBrief[]
  todo_count: number
  hot_faqs: { id: string; question: string; category: string }[]
  countdown_days: number | null
  guide_text: string
  badges?: HomeBadges
}

export interface HomeBadges {
  unread_messages: number
  pending_materials: number
  pending_requests: number
  current_node_id: string | null
  current_node_name: string
  must_do: string[]
}

export interface MapPoint {
  id: string
  name: string
  category: string
  longitude: number
  latitude: number
  address: string
  description: string
  open_time: string
  phone: string
  is_key_point: boolean
  tags: string[]
}

export interface MapRoute {
  id: string
  name: string
  route_type: string
  from_point_id: string | null
  to_point_id: string | null
  from_point_name: string
  to_point_name: string
  waypoints: { name: string; longitude: number; latitude: number }[]
  polyline: string
  distance_m: number
  duration_min: number
  description: string
  steps: string[]
  is_recommended: boolean
}

export interface MapData {
  campus: {
    id: string
    name: string
    address: string
    longitude: number
    latitude: number
    zoom: number
    guide_text: string
    base_map_image: string
    map_bounds: { min_lng: number; min_lat: number; max_lng: number; max_lat: number } | null
  }
  points: MapPoint[]
  routes: MapRoute[]
}

export interface Material {
  id: string
  node_id: string | null
  material_key: string
  label: string
  file_name: string
  file_path: string
  file_size: number
  status: string
  review_comment: string
}

export interface ChatCitation {
  index: number
  document_title: string
  snippet: string
  page_no: number
  score: number
}

export interface ChatAction {
  type: string
  label: string
  path: string
}

/** 后端 meta.degraded：模型调用失败时链路会降级，但回答照常产出，必须让用户看见 */
export interface ChatDegraded {
  degraded: boolean
  reason: string
  provider: string
}

export interface ChatBubble {
  id: string
  role: 'user' | 'assistant'
  content: string
  citations?: ChatCitation[]
  actions?: ChatAction[]
  suggestions?: { id: string; question: string; answer: string }[]
  streaming?: boolean
  isFallback?: boolean
  messageId?: string
  feedback?: number
  degraded?: ChatDegraded
}

/** GET /student/chat/sessions */
export interface ChatSessionBrief {
  id: string
  title: string
  message_count: number
  created_at: string | null
}

/** GET /student/chat/sessions/{id}/messages */
export interface ChatMessageRecord {
  id: string
  role: 'user' | 'assistant'
  content: string
  citations: ChatCitation[]
  latency_ms: number
  is_fallback: boolean
  feedback: number
  created_at: string | null
}
