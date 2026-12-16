// Synthetic SwiftUI colors with deliberate drift from examples/code/ds.
import SwiftUI

extension Color {
    static let brandPrimary = Color(red: 36 / 255, green: 87 / 255, blue: 166 / 255)
    static let danger = Color(hex: "#C92A2A")          // drift: DS danger is #D92D20
    static let link = brandPrimary                      // alias inside the same type
    // static let old = Color(red: 1, green: 0, blue: 0)  (a comment: not read)
    static var dynamicBackground: Color {               // computed: not read
        Color(UIColor { $0.userInterfaceStyle == .dark ? .black : .white })
    }
}

enum Palette {
    static let promoPink = Color(.sRGB, red: 1, green: 0, blue: 0.667, opacity: 1)   // not in the DS
}
