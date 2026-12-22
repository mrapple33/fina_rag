import { request } from './client'

export interface GraphNode {
  key: string
  title: string
  domain: 'banking' | 'securities' | 'insurance'
  kind: 'Domain' | 'Document' | 'Chapter' | 'Article' | 'Chunk'
  file_name?: string
  doc_id?: string
  import_id?: string
  position: number
}

export interface Neighbor {
  node: GraphNode
  rel: 'CONTAINS' | 'HAS_CHUNK' | 'NEXT' | 'REFERENCES'
  outgoing: boolean
}

export interface Neighborhood {
  center: GraphNode
  neighbors: Neighbor[]
  more: boolean
  content?: string
  warning?: string
}

export const graphApi = {
  search(domain: string, q: string, offset: number) {
    const params = new URLSearchParams({ domain, q, offset: String(offset) })
    return request<{ items: GraphNode[]; more: boolean }>('/api/graph/search?' + params)
  },
  neighbors(key: string, offset: number) {
    const params = new URLSearchParams({ key, offset: String(offset) })
    return request<Neighborhood>('/api/graph/neighbors?' + params)
  },
}
