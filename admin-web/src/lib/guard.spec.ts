import { describe, expect, it } from 'vitest'

import { PASSWORD_PATH, passwordChangeTarget } from './guard'

describe('passwordChangeTarget', () => {
  it('未改密用户访问业务页时跳到改密页', () => {
    expect(passwordChangeTarget({ must_change_password: true }, '/')).toBe(PASSWORD_PATH)
    expect(passwordChangeTarget({ must_change_password: true }, '/students')).toBe(PASSWORD_PATH)
  })

  it('未改密用户停留在改密页时放行', () => {
    expect(passwordChangeTarget({ must_change_password: true }, PASSWORD_PATH)).toBeNull()
  })

  it('已改密用户不受影响', () => {
    expect(passwordChangeTarget({ must_change_password: false }, '/')).toBeNull()
  })

  it('无用户信息时不额外跳转（交给登录守卫处理）', () => {
    expect(passwordChangeTarget(null, '/')).toBeNull()
    expect(passwordChangeTarget(undefined, '/students')).toBeNull()
  })
})
