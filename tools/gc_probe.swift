import Foundation
import GameController

let sem = DispatchSemaphore(value: 0)
DispatchQueue.main.asyncAfter(deadline: .now() + 3.0) { sem.signal() }
while sem.wait(timeout: .now() + 0.1) == .timedOut { RunLoop.current.run(mode: .default, before: Date().addingTimeInterval(0.05)) }

let pads = GCController.controllers()
print("controllerCount=\(pads.count)")
for c in pads {
    print("--- vendor=\(c.vendorName ?? "?") category=\(c.productCategory) attached=\(c.isAttachedToDevice)")
    let p = c.physicalInputProfile
    print("    elements=\(p.elements.count)")
    for k in p.elements.keys.sorted() { print("      .\(k)") }
    if let g = c.extendedGamepad {
        print("    extended: A=\(g.buttonA.isPressed) B=\(g.buttonB.isPressed) X=\(g.buttonX.isPressed) Y=\(g.buttonY.isPressed)")
        print("    dpad: U=\(g.dpad.up.isPressed) D=\(g.dpad.down.isPressed) L=\(g.dpad.left.isPressed) R=\(g.dpad.right.isPressed)")
        print("    LT=\(g.leftTrigger.value) RT=\(g.rightTrigger.value) L1=\(g.leftShoulder.isPressed) R1=\(g.rightShoulder.isPressed)")
        print("    LX=\(g.leftThumbstick.xAxis.value) LY=\(g.leftThumbstick.yAxis.value) RX=\(g.rightThumbstick.xAxis.value) RY=\(g.rightThumbstick.yAxis.value)")
        print("    Menu=\(g.buttonMenu.isPressed) Options=\(g.buttonOptions?.isPressed ?? false) Home=\(g.buttonHome?.isPressed ?? false)")
    } else { print("    extended: NONE") }
}
