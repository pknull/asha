# nwdiag network diagram

Use `network` blocks for segments. Repeat a node identifier across networks to show a shared device with separate interfaces. Use examples from the documentation-only address ranges when illustrating invented networks.

```plantuml
@startnwdiag
nwdiag {
  network counter {
    address = "192.0.2.0/24"
    clerk [address = "192.0.2.10"];
    gateway [address = "192.0.2.1"];
  }
  network printing {
    address = "198.51.100.0/24"
    gateway [address = "198.51.100.1"];
    printer [address = "198.51.100.20"];
  }
}
@endnwdiag
```
