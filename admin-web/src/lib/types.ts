/** 前端通用类型：表单字段与表格列描述。 */

import type { FieldFormat } from '@shared/validation'

export type FieldType =
  | 'text'
  | 'textarea'
  | 'number'
  | 'select'
  | 'switch'
  | 'date'
  | 'color'
  | 'password'
  | 'tags'
  | 'image'

export interface FieldOption {
  label: string
  value: string | number
}

export interface FieldSpec {
  key: string
  label: string
  type?: FieldType
  options?: FieldOption[]
  required?: boolean
  placeholder?: string
  hint?: string
  /** 栅格占宽，1-12 */
  span?: number
  rows?: number
  min?: number
  max?: number
  step?: number
  suffix?: string
  disabled?: boolean
  /** 语义格式：手机号、邮箱、账号、编码等，校验与输入法提示一并生效 */
  format?: FieldFormat
  /** 文本最大长度；未声明时按控件类型取默认上限 */
  maxLength?: number
  minLength?: number
  /** 正则（字符串形式，便于在 spec 里声明），与 patternMessage 配套 */
  pattern?: string
  patternMessage?: string
  /** number 类型专用：是否必须为整数 */
  integer?: boolean
  inputMode?: 'text' | 'numeric' | 'tel' | 'email' | 'decimal' | 'url'
  /** 技术参数，默认折叠在“高级设置”里，避免非技术用户误填 */
  advanced?: boolean
  /** type=image 时传给后端的上传用途：logo | cover | base_map */
  uploadKind?: string
}

export interface ColumnSpec {
  key: string
  label: string
  width?: string
  align?: 'left' | 'center' | 'right'
  mono?: boolean
  /** 文本截断长度 */
  max?: number
}

export interface Campus {
  id: string
  name: string
  code: string
  address: string
  longitude: number
  latitude: number
  zoom: number
  map_provider: string
  map_key: string
  base_map_image: string
  /** 底图地理边界：图片左下角与右上角经纬度；为空表示自动投影 */
  map_min_lng: number | null
  map_min_lat: number | null
  map_max_lng: number | null
  map_max_lat: number | null
  /** 这批边界属于哪张底图；与 base_map_image 不一致表示换图后待校准 */
  map_calibrated_image: string
  /** 上一次校准的快照，用于一键还原 */
  map_prev_bounds: {
    image: string
    min_lng: number
    min_lat: number
    max_lng: number
    max_lat: number
  } | null
  guide_text: string
  is_main: boolean
  is_active: boolean
  sort_order: number
}

export interface Department {
  id: string
  campus_id: string
  name: string
  code: string
  contact: string
  phone: string
  location: string
  description: string
  major_count: number
  sort_order: number
}

export interface Major {
  id: string
  department_id: string
  name: string
  code: string
  level: string
  duration: number
  tuition: string
  department_name: string
  sort_order: number
}

export interface Dorm {
  id: string
  campus_id: string
  name: string
  code: string
  gender: string
  floors: number
  rooms: number
  capacity: number
  checkin_point_id: string | null
  checkin_point_name: string
  description: string
  sort_order: number
}

export interface CheckinPoint {
  id: string
  campus_id: string
  name: string
  code: string
  point_type: string
  address: string
  longitude: number | null
  latitude: number | null
  open_time: string
  contact: string
  phone: string
  description: string
  sort_order: number
  is_active: boolean
}

export interface MapPoint {
  id: string
  campus_id: string
  name: string
  category: string
  longitude: number
  latitude: number
  address: string
  icon: string
  color: string
  description: string
  open_time: string
  phone: string
  images: string[]
  tags: string[]
  is_public: boolean
  is_key_point: boolean
  sort_order: number
}

export interface MapRoute {
  id: string
  campus_id: string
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
  is_active: boolean
  sort_order: number
}

export interface FlowNode {
  id?: string
  code: string
  name: string
  order_no: number
  node_type: string
  description: string
  icon: string
  is_required: boolean
  form_fields: FormFieldSpec[]
  required_materials: MaterialSpec[]
  need_verify: boolean
  verifier_role: string
  checkin_point_id: string | null
  estimated_minutes: number
  config: Record<string, unknown>
  depends_on: string[]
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

export interface FlowTemplate {
  id: string
  campus_id: string
  name: string
  code: string
  version: number
  status: string
  description: string
  audience: string
  is_active: boolean
  published_at: string | null
  node_count: number
  student_count: number
  nodes?: FlowNode[]
  updated_at?: string
}

export interface Student {
  id: string
  student_no: string
  name: string
  gender: string
  id_card_mask: string
  phone: string
  email: string
  class_name: string
  room_no: string
  bed_no: string
  hometown: string
  checkin_status: string
  progress_percent: number
  department_id: string | null
  major_id: string | null
  dorm_building_id: string | null
  department_name: string
  major_name: string
  dorm_name: string
  is_active: boolean
  checkin_at: string | null
  /** 为空表示尚未走「名单激活」，学生还不能登录 */
  activated_at?: string | null
}

export interface ProgressItem {
  node_id: string
  code: string
  name: string
  node_type: string
  description: string
  order_no: number
  status: string
  is_required: boolean
  need_verify: boolean
  blocked_by: string[]
  can_submit: boolean
  submitted_at: string | null
  verified_at: string | null
  reject_reason: string
  material_count: number
  form_data: Record<string, unknown>
  form_fields: FormFieldSpec[]
  required_materials: MaterialSpec[]
}

export interface ProgressOverview {
  template_id: string | null
  template_name: string
  percent: number
  completed: number
  total: number
  items: ProgressItem[]
}
