import SwiftUI

struct PrimaryButton: View {
    let title: String
    let accent = Color(red: 1, green: 0.533, blue: 0)   // a raw color in a view

    var body: some View {
        VStack(spacing: 13) {
            Text(title)
                .padding(.horizontal, 16)
                .padding(.vertical, 10)
                .background(Color.brandPrimary)
        }
    }
}

struct PrimaryButton_Previews: PreviewProvider {
    static var previews: some View { PrimaryButton(title: "Go") }
}
