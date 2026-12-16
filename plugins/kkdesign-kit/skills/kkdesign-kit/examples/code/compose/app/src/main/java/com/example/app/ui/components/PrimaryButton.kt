package com.example.app.ui.components

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.padding
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.tooling.preview.Preview
import androidx.compose.ui.unit.dp

@Composable
fun PrimaryButton(text: String, modifier: Modifier = Modifier) {
    Column(
        modifier = modifier.padding(horizontal = 13.dp, vertical = 8.dp),
        verticalArrangement = Arrangement.spacedBy(16.dp),
    ) {
        Label(text, color = Color(0xFFFF8800))
    }
}

@Composable
fun RatingStars(count: Int) {
}

@Composable
private fun Label(text: String, color: Color) {
}

@Preview
@Composable
fun PrimaryButtonPreview() {
    PrimaryButton("Go")
}
