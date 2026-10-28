/** 路由守卫的纯函数部分：便于单测，不依赖 router 实例。 */

export const PASSWORD_PATH = '/password'

export interface PasswordGuardUser {
  must_change_password?: boolean
}

/**
 * 未改密用户只能待在改密页。
 * 返回跳转目标；null 表示放行。
 */
export function passwordChangeTarget(
  user: PasswordGuardUser | null | undefined,
  path: string,
): string | null {
  if (!user?.must_change_password) return null
  return path === PASSWORD_PATH ? null : PASSWORD_PATH
}
