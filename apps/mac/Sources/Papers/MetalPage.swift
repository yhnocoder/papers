import AppKit
import Metal
import simd

struct Curl {
  struct Node {
    var point: SIMD4<Float>
    var normal: SIMD4<Float>
  }

  static let cameraDistance: Float = 6.45
  static let columns = 88
  static let rows = 28

  static var indices: [UInt16] {
    var triangles = [UInt16]()
    let stride = UInt16(columns + 1)
    for j in 0..<rows {
      for i in 0..<columns {
        let a = UInt16(j * (columns + 1) + i)
        triangles += [a, a + 1, a + stride, a + 1, a + 1 + stride, a + stride]
      }
    }
    return triangles
  }

  struct Bend {
    let base: Float
    let lift: Float
    let flex: Float
    let twist: Float

    init(_ t: Float, _ twist: Float) {
      base = .pi * t
      lift = sin(base)
      let lead = max(0, cos(.pi * t * t * t))
      flex = 3.2 * lift * (lead + 0.65 * (1 - lead))
      self.twist = twist
    }

    func angle(_ u: Float, _ v: Float) -> Float {
      let amplitude = flex * (1 + twist * (1 - 2 * v))
      return min(.pi, max(0, base + amplitude * pow(u, 1.35) - 0.4 * lift * exp(-u / 0.2)))
    }

    func edge(at v: Float) -> Float {
      var x: Float = 0
      var z: Float = 0
      let ds = 1 / Float(columns)
      for i in 0..<columns {
        let phi = angle((Float(i) + 0.5) * ds, v)
        x += ds * cos(phi)
        z += ds * sin(phi)
      }
      return x / (1 - z / cameraDistance)
    }
  }

  static func ease(_ time: CGFloat) -> CGFloat {
    time < 0.5 ? 0.5 * pow(2 * time, 1.6) : 1 - 0.5 * pow(2 - 2 * time, 2.4)
  }

  static func progress(distance: CGFloat, forward: Bool, height: CGFloat, twist: CGFloat, single: Bool = false)
    -> CGFloat
  {
    if distance <= 0 { return 0 }
    let travel: CGFloat = single ? 1.2 : 2
    if distance >= travel { return 1 }
    let target = Float(forward ? 1 - distance : 1 - travel + distance)
    var low: Float = 0
    var high: Float = 1
    for _ in 0..<12 {
      let mid = (low + high) / 2
      let x = Bend(mid, Float(twist)).edge(at: Float(height))
      if x > target { low = mid } else { high = mid }
    }
    let t = CGFloat((low + high) / 2)
    return forward ? t : 1 - t
  }

  static func mesh(progress: Float, twist: Float) -> [Node] {
    let bend = Bend(progress, twist)
    let ds = 1 / Float(columns)
    var vertices = [Node]()
    vertices.reserveCapacity((columns + 1) * (rows + 1))
    for row in 0...rows {
      let v = Float(row) / Float(rows)
      var x: Float = 0
      var z: Float = 0
      for col in 0...columns {
        let u = Float(col) * ds
        if col > 0 {
          let mid = u - 0.5 * ds
          let angle = bend.angle(mid, v)
          x += ds * cos(angle)
          z += ds * sin(angle)
        }
        vertices.append(Node(point: [x, v - 0.5, z, u], normal: [0, 0, 0, v]))
      }
    }
    let stride = columns + 1
    for row in 0...rows {
      for col in 0...columns {
        let i = row * stride + col
        let along = vertices[i + (col == columns ? 0 : 1)].point - vertices[i - (col == 0 ? 0 : 1)].point
        let across = vertices[i + (row == rows ? 0 : stride)].point - vertices[i - (row == 0 ? 0 : stride)].point
        let y = across.y * Float(Sheet.height / Sheet.width)
        let n = normalize(SIMD3<Float>(-along.z * y, along.z * across.x - along.x * across.z, along.x * y))
        vertices[i].normal = SIMD4(n, vertices[i].normal.w)
      }
    }
    return vertices
  }
}

@MainActor
final class MetalPage {
  struct Scene {
    let extent: SIMD2<Float>
    let binding: SIMD2<Float>
    let leaf: SIMD2<Float>
    let light: Float
    let single: Float
    let cameraDistance: Float
    let progress: Float
  }

  let device: MTLDevice
  private let queue: MTLCommandQueue
  private let leaf: MTLRenderPipelineState
  private let shade: MTLRenderPipelineState
  private let cast: MTLRenderPipelineState
  private let daylight: MTLRenderPipelineState
  private let depthState: MTLDepthStencilState
  private let triangles: MTLBuffer
  private let count: Int
  private var depth: MTLTexture?
  private var shadow: MTLTexture?
  private var stock = [Int: MTLTexture]()

  init(device: MTLDevice) throws {
    self.device = device
    queue = device.makeCommandQueue()!
    let library: MTLLibrary
    if let compiled = Bundle.main.url(forResource: "Turn", withExtension: "metallib"),
      let binary = try? device.makeLibrary(URL: compiled)
    {
      library = binary
    } else {
      let source = try String(contentsOf: resource("Turn.metal"), encoding: .utf8)
      library = try device.makeLibrary(source: source, options: nil)
    }
    func pipeline(_ vertex: String, _ fragment: String, mask: Bool = false, depth: Bool = true) throws
      -> MTLRenderPipelineState
    {
      let setup = MTLRenderPipelineDescriptor()
      setup.vertexFunction = library.makeFunction(name: vertex)
      setup.fragmentFunction = library.makeFunction(name: fragment)
      setup.depthAttachmentPixelFormat = depth ? .depth16Unorm : .invalid
      let color = setup.colorAttachments[0]!
      color.pixelFormat = mask ? .r8Unorm : .bgra8Unorm
      color.isBlendingEnabled = true
      color.sourceRGBBlendFactor = .one
      color.sourceAlphaBlendFactor = .one
      color.destinationRGBBlendFactor = mask ? .one : .oneMinusSourceAlpha
      color.destinationAlphaBlendFactor = color.destinationRGBBlendFactor
      return try device.makeRenderPipelineState(descriptor: setup)
    }
    leaf = try pipeline("leafVertex", "leafFragment")
    shade = try pipeline("quadVertex", "shade")
    cast = try pipeline("shadowVertex", "castShadow", mask: true, depth: false)
    daylight = try pipeline("quadVertex", "daylight", depth: false)
    let depth = MTLDepthStencilDescriptor()
    depth.depthCompareFunction = .lessEqual
    depth.isDepthWriteEnabled = true
    depthState = device.makeDepthStencilState(descriptor: depth)!
    let indices = Curl.indices
    count = indices.count
    triangles = device.makeBuffer(bytes: indices, length: indices.count * MemoryLayout<UInt16>.stride)!
  }

  func light(target: MTLTexture, size: CGSize, time: TimeInterval, drawable: CAMetalDrawable? = nil)
    -> MTLCommandBuffer?
  {
    let descriptor = MTLRenderPassDescriptor()
    descriptor.colorAttachments[0].texture = target
    descriptor.colorAttachments[0].loadAction = .clear
    descriptor.colorAttachments[0].clearColor = MTLClearColorMake(0, 0, 0, 0)
    descriptor.colorAttachments[0].storeAction = .store
    guard let command = queue.makeCommandBuffer(),
      let encoder = command.makeRenderCommandEncoder(descriptor: descriptor)
    else { return nil }
    var params = SIMD4<Float>(Float(size.width), Float(size.height), Float(time), 0)
    encoder.setRenderPipelineState(daylight)
    encoder.setFragmentBytes(&params, length: MemoryLayout<SIMD4<Float>>.stride, index: 0)
    encoder.drawPrimitives(type: .triangle, vertexStart: 0, vertexCount: 3)
    encoder.endEncoding()
    if let drawable { command.present(drawable) }
    command.commit()
    return command
  }

  func reset() { stock.removeAll() }

  func prepare(_ pages: Set<Int>, source: (Int) -> CGImage) {
    stock = stock.filter { pages.contains($0.key) }
    for i in pages.sorted() where stock[i] == nil {
      let image = source(i)
      let spec = MTLTextureDescriptor.texture2DDescriptor(
        pixelFormat: .bgra8Unorm, width: image.width,
        height: image.height, mipmapped: true)
      spec.usage = .shaderRead
      guard let pixels = image.dataProvider?.data, let data = CFDataGetBytePtr(pixels),
        let map = device.makeTexture(descriptor: spec), let cmd = queue.makeCommandBuffer(),
        let blit = cmd.makeBlitCommandEncoder()
      else { continue }
      map.replace(
        region: MTLRegionMake2D(0, 0, image.width, image.height), mipmapLevel: 0, withBytes: data,
        bytesPerRow: image.bytesPerRow)
      blit.generateMipmaps(for: map)
      blit.endEncoding()
      cmd.commit()
      stock[i] = map
    }
  }

  private func surfaces(_ target: MTLTexture) {
    guard target.width != depth?.width || target.height != depth?.height else { return }
    let z = MTLTextureDescriptor.texture2DDescriptor(
      pixelFormat: .depth16Unorm, width: target.width,
      height: target.height, mipmapped: false)
    z.storageMode = .memoryless
    z.usage = .renderTarget
    depth = device.makeTexture(descriptor: z)
    let mask = MTLTextureDescriptor.texture2DDescriptor(
      pixelFormat: .r8Unorm, width: max(1, target.width / 4),
      height: max(1, target.height / 4), mipmapped: false)
    mask.storageMode = .private
    mask.usage = [.shaderRead, .renderTarget]
    shadow = device.makeTexture(descriptor: mask)
  }

  func render(
    target: MTLTexture, frame: CGRect, extent: CGSize, front: Int, back: Int, single: Bool,
    progress: CGFloat, twist: CGFloat, drawable: CAMetalDrawable? = nil
  ) -> MTLCommandBuffer? {
    guard let face = stock[front], let other = stock[back], let cmd = queue.makeCommandBuffer() else { return nil }
    surfaces(target)
    guard let shadow, let depth else { return nil }
    let mesh = Curl.mesh(progress: Float(progress), twist: Float(twist))
    guard let positions = device.makeBuffer(bytes: mesh, length: mesh.count * MemoryLayout<Curl.Node>.stride) else {
      return nil
    }
    var scene = Scene(
      extent: [Float(extent.width), Float(extent.height)],
      binding: [Float(frame.minX), Float(frame.midY)], leaf: [Float(frame.width), Float(frame.height)],
      light: sin(.pi * Float(progress)), single: single ? 1 : 0, cameraDistance: Curl.cameraDistance,
      progress: Float(progress))
    func pass(_ texture: MTLTexture) -> MTLRenderPassDescriptor {
      let pass = MTLRenderPassDescriptor()
      let color = pass.colorAttachments[0]!
      color.texture = texture
      color.loadAction = .clear
      color.clearColor = MTLClearColorMake(0, 0, 0, 0)
      color.storeAction = .store
      return pass
    }
    func draw(_ encoder: MTLRenderCommandEncoder, instances: Int) {
      encoder.setVertexBuffer(positions, offset: 0, index: 0)
      encoder.setVertexBytes(&scene, length: MemoryLayout<Scene>.stride, index: 1)
      encoder.drawIndexedPrimitives(
        type: .triangle, indexCount: count, indexType: .uint16, indexBuffer: triangles,
        indexBufferOffset: 0, instanceCount: instances)
    }
    guard let mask = cmd.makeRenderCommandEncoder(descriptor: pass(shadow)) else { return nil }
    mask.setRenderPipelineState(cast)
    draw(mask, instances: 48)
    mask.endEncoding()
    let main = pass(target)
    main.depthAttachment.texture = depth
    main.depthAttachment.loadAction = .clear
    main.depthAttachment.clearDepth = 1
    main.depthAttachment.storeAction = .dontCare
    guard let encoder = cmd.makeRenderCommandEncoder(descriptor: main) else { return nil }
    encoder.setRenderPipelineState(shade)
    encoder.setFragmentBytes(&scene, length: MemoryLayout<Scene>.stride, index: 1)
    encoder.setFragmentTexture(shadow, index: 0)
    encoder.drawPrimitives(type: .triangle, vertexStart: 0, vertexCount: 3)
    encoder.setFrontFacing(.clockwise)
    encoder.setDepthStencilState(depthState)
    encoder.setRenderPipelineState(leaf)
    encoder.setFragmentTexture(face, index: 0)
    encoder.setFragmentTexture(other, index: 1)
    draw(encoder, instances: 1)
    encoder.endEncoding()
    if let drawable { cmd.present(drawable) }
    cmd.commit()
    return cmd
  }
}
