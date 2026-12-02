import type { EntryRow } from './types'

export type ItemRow = EntryRow & {
  分项编号: string
  分项名称: string
  分项金额: number
  原分项金额?: number
  已付金额: number
  未付金额: number
  验收状态: string
  验收资料: string
  签收凭据: string
  结算金额: number
}

export type ReleaseRow = EntryRow & {
  放行凭单号: string
  本次放行金额: number
  已入账金额: number
  未入账金额: number
  关联付款单: string
  放行分项?: ItemSnapshot[]
}

export type ItemSnapshot = {
  分项编号: string
  分项名称: string
  分项金额: number
  未付金额: number
  验收状态: string
  验收资料: string
  签收凭据: string
}

export type PaymentRow = EntryRow & {
  付款单号: string
  放行凭单号: string
  本次支付金额: number
  已到账金额: number
  入账分项: string
  回执号: string
  办理状态: string
  入账明细?: { 分项编号: string; 分项名称: string; 入账金额: number }[]
}

export type VoucherDetail = {
  凭单: ReleaseRow
  合同: { 合同编号: string; 合同金额: number; 签约方: string; 服务内容: string }
  凭单放行金额: number
  已入账金额: number
  未入账金额: number
  当次能付金额: number
  当前可放行金额: number
  放行分项: ItemSnapshot[]
  当前可付分项: ItemRow[]
  验收认定变化: string[]
  付款记录: PaymentRow[]
}

export type ContractBalance = {
  合同编号: string
  合同金额: number
  签约方: string
  服务内容: string
  合同状态: string
  分项: ItemRow[]
  分项总额: number
  已付金额: number
  未付金额: number
  可放行金额: number
  已结算金额: number
  放行凭单: ReleaseRow[]
  付款记录: PaymentRow[]
}

export type SettlementDetail = ContractBalance & {
  本次放行凭单: string
  本次付款单: PaymentRow | null
  本次入账明细: { 分项编号: string; 分项名称: string; 入账金额: number }[]
  本次入账金额: number
  本次未入账分项: ItemRow[]
  未付分项: ItemRow[]
  以前到账记录: PaymentRow[]
}
