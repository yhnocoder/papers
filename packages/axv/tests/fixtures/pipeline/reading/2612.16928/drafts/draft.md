# 清华等把 MoE 张量并行的下投影也按输出维切分，解码时整层比专家并行快最多 1.4 倍

MoE 层的专家权重要分到多张卡上，常见的两种切法各有短板。[[expert-parallelism|EP]] 让每张卡持有若干完整专家，token 去哪张卡由路由决定，所以各卡负载会不均，dispatch 的 all-to-all 也要等路由算完、很难和计算重叠。经典 TP 把每个专家切到所有卡上，没有这两个问题，但它的下投影（FC2）是沿[[contraction-dimension|累加维]]切的：中间维 2048 分到 8 卡，每张卡的矩阵乘只累加 256 长就要写出完整的 6144 维输出。单测这个[[grouped-gemm|GroupGEMM]]，专家 token 多时吞吐只有 EP 的 24%。

这篇的 ==DualCol TP== 把 FC2 也改成按输出维切，每张卡累加完整的 2048 维、只算 1/8 的输出列。代价是 FC2 之前每张卡都需要完整的中间激活，于是一层里有三次通信：入口 all-gather token（不依赖路由，可以和 router 同时跑），FC1 和 FC2 之间 all-gather 中间激活，出口用一次很小的 all-to-all 把各卡算好的输出切片送回 token 所在的卡拼起来。

![三种切法下一张卡持有的权重（左，阴影部分）和要做的通信（右，灰框宽度正比于每 token 接收字节数）。DualCol TP 多出中间 8.1 KB 的 all-gather，出口则从 10.8 KB 缩到 1.3 KB。](https://arxiv.org/html/2612.16928v1/layouts.svg)

新增的中间 all-gather 占一张卡接收字节的 65%，方案成不成立就看它能不能被遮住。作者的做法是 FC1 每算完一块就用 multicast 发给所有卡，FC2 对已经到齐的块直接开算，两者融合成一个 [[persistent-kernel]]。为了量出实际暴露的时间，他们做了一个对照：代码完全不变，只把所有远端地址指向本地 buffer，两次延迟之差就是没遮住的通信。整层测下来，8192 token（8 卡合计）时链路传输共需 145 µs，只有 11.4 µs 暴露出来，占层延迟 3.5%；EP 同样条件下暴露 41.0 µs。

整层延迟在 8×Blackwell、NVFP4 权重和激活、HY4 的 MoE 形状（256 专家选 8）上测。总 batch 2048 token 时 DualCol TP 约 150 µs，EP 约 202 µs，经典 TP 约 248 µs；8192 token 时三者是 318、371、639 µs。接进 vLLM 做 PD 分离部署、约 110k 上下文、带 MTP 的解码，只切换 MoE 这一项，单步延迟平均降 8.1%，最多降 10.1%。

这个优势有适用范围。中间 all-gather 的量随卡数和激活位宽增长，激活换成 MXFP8 后，DualCol TP 只在约 3000 token 以下比 EP 快，到 65536 token 时 EP 反过来快 1.4 倍。作者的 roofline 估算还显示，NVLink 带宽不变的话，大约 10 张卡时这次通信就遮不住了。

几点保留意见。加速里有一部分来自整层的调度优化（多 stream、kernel 融合等），EP baseline 用的是 MegaMoE，并没有做同样的整层协同调度，作者自己也说把 dispatch 换成 token all-gather 后 EP 能获得类似重叠，所以 1.4 倍不能全算给切法。三个实现是在不同机器和软件镜像上测的。权重是合成的、路由近似均匀，最忙的卡只比平均多 4.4%，真实流量下 EP 负载不均的代价没有测到。

对做部署的人，如果 MoE 跑在单个 8 卡 NVLink 域内、中间维明显小于 hidden、激活能用 FP4，这种切法可以替掉按 batch 在 TP 和 EP 之间二选一的做法。做 RL 后训练的人可能更在意另一点：每个点积都在一张卡上累加完、通信只做拼接，固定 kernel 内和专家间的求和顺序后，routed expert 的输出在任意卡数下[[bitwise-reproducibility|逐位一致]]，rollout 和训练用不同并行度时少一个[[train-inference-mismatch|训推不一致]]的来源。
