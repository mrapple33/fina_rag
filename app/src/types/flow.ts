/** 节点进度类型。导入流程与检索流程共用。 */

export type NodeStatus = 'pending' | 'running' | 'done' | 'failed'

export interface FlowNode {
  name: string
  label: string
  status: NodeStatus
  elapsed?: number
  error?: string
}

/** 后端 node 事件的数据体，结构与 FlowNode 一致。 */
export type NodeEvent = FlowNode
