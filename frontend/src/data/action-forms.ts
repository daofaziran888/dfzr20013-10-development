/** 各模块动作需要随请求提交的补充字段，工作台据此弹出办理表单。 */

export type ActionFormField = {
  name: string
  label: string
  placeholder?: string
  required?: boolean
}

export const ACTION_FORMS: Record<string, ActionFormField[]> = {
  'contract_item:验收通过': [
    { name: '验收资料', label: '验收资料', placeholder: '验收单/照片编号', required: true },
    { name: '签收凭据', label: '签收凭据', placeholder: '签收单编号', required: true },
    { name: '认定金额', label: '认定金额', placeholder: '扣款后按现场认定填写，可留空' },
  ],
  'contract_item:补验认定': [
    { name: '验收资料', label: '补验资料', placeholder: '补验报告编号', required: true },
    { name: '签收凭据', label: '签收凭据', placeholder: '补签单编号', required: true },
    { name: '认定金额', label: '认定金额', placeholder: '补验后认定金额，可留空' },
  ],
  'contract_item:验收退回': [
    { name: '验收资料', label: '退回依据', placeholder: '返工/整改记录' },
    { name: '备注', label: '退回说明', placeholder: '不合格项说明' },
  ],
  'retention_payment:确认到账': [
    { name: '到账金额', label: '到账金额', placeholder: '实际到账金额' },
    { name: '回执号', label: '回执号', placeholder: '银行回执编号', required: true },
  ],
  'post_wedding:办理尾款': [
    { name: '办理人员', label: '办理人员', placeholder: '本次收尾经办人' },
  ],
  'post_wedding:完成结算': [
    { name: '放行凭单号', label: '放行凭单号', placeholder: '留空则用本次已办理的凭单' },
    { name: '本次支付金额', label: '本次支付金额', placeholder: '留空按凭单剩余额度' },
    { name: '回执号', label: '回执号', placeholder: '银行回执编号', required: true },
    { name: '到账金额', label: '到账金额', placeholder: '留空按本次支付金额' },
  ],
}

export function actionFormFields(moduleKey: string, action: string): ActionFormField[] {
  return ACTION_FORMS[`${moduleKey}:${action}`] ?? []
}
