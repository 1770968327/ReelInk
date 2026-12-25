package app.reelink.mobile;

import android.content.Context;
import android.content.res.ColorStateList;
import android.graphics.Typeface;
import android.view.Gravity;
import android.widget.*;

/** Kept native so startup and recovery also work when the renderer is unavailable. */
final class StartupPanel extends ScrollView {
    StartupPanel(Context context,boolean dark,String title,String description,Runnable reload) {
        super(context);
        setFillViewport(true);
        setClickable(true);
        setBackgroundColor(dark?0xff14171d:0xfff6f8fd);
        setOverScrollMode(OVER_SCROLL_NEVER);
        LinearLayout body=new LinearLayout(context);
        body.setOrientation(LinearLayout.VERTICAL);
        body.setGravity(Gravity.CENTER);
        body.setPadding(dp(24),dp(28),dp(24),dp(28));
        ImageView icon=new ImageView(context);
        icon.setImageResource(R.mipmap.launcher);
        body.addView(icon,dp(56),dp(56));
        TextView heading=new TextView(context);
        heading.setGravity(Gravity.CENTER);
        heading.setTextColor(dark?0xffeef2fc:0xff112449);
        heading.setTextSize(20);
        heading.setTypeface(Typeface.DEFAULT_BOLD);
        heading.setText(title);
        heading.setPadding(0,dp(14),0,dp(5));
        heading.setAccessibilityHeading(true);
        body.addView(heading);
        if(description!=null) {
            TextView hint=new TextView(context);
            hint.setMaxWidth(dp(310));
            hint.setGravity(Gravity.CENTER);
            hint.setTextSize(14);
            hint.setLineSpacing(dp(3),1);
            hint.setTextColor(dark?0xffb4c2d9:0xff52688d);
            hint.setText(description);
            body.addView(hint);
        }
        if(reload!=null) {
            Button action=new Button(context);
            action.setText("重新加载");
            action.setTextSize(16);
            action.setTextColor(0xffffffff);
            action.setMinWidth(dp(192));
            action.setMinHeight(dp(58));
            action.setBackgroundTintList(ColorStateList.valueOf(0xff2455db));
            action.setOnClickListener(v->{ v.setEnabled(false);reload.run(); });
            LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(-2,-2);
            lp.topMargin=dp(16);
            body.addView(action,lp);
        }
        addView(body,new LayoutParams(-1,-2));
    }
    private int dp(int units) { return Math.round(units*getResources().getDisplayMetrics().density); }
}
