from pymongo import MongoClient
from werkzeug.security import generate_password_hash

def seed_database():
    print("Connecting to MongoDB...")
    # Change URI if you moved to Atlas, otherwise leave as localhost
    client = MongoClient("mongodb://localhost:27017/")
    db = client['internship_matching_db']

    # Clear old data so we start fresh
    db.students.drop()
    db.employers.drop()
    db.internships.drop()
    db.applications.drop()

    print("Creating the demo student account...")
    students_data = [
        {
            "name": "Aarav Patel", "email": "aarav@test.com", "password": generate_password_hash("123456789"), "phone": "0123456789",
            "location": "Mumbai, MH",
            "skills": "Python, Embedded C, Arduino, Raspberry Pi, MATLAB", 
            "interests": "IoT, Robotics, Automation, Smart Devices", 
            "aspirations": "I want to build hardware systems that integrate with cloud AI.", 
            "academic_background": "B.E. Electronics and Telecommunication Engineering, Shah & Anchor Kutchhi Engineering College"
        }
    ]
    db.students.insert_many(students_data)

    # No password, so nobody can log in as these companies; they exist for the demo student to match against.
    print("Creating 10 sample companies with one internship each...")
    employers_data = [
        {
            "company_name": "TechForge Hardware", "email": "hr@techforge.com", 
            "position_offered": "Embedded Systems Intern", 
            "description": "Join our R&D team to design next-generation smart home devices. We need someone passionate about hardware-software integration.", 
            "required_skills": "Embedded C, Microcontrollers, Arduino, Python", 
            "location_of_work": "Navi Mumbai, MH", "stipend": "₹15,000/month"
        },
        {
            "company_name": "NeuroNet Labs", "email": "hiring@neuronet.ai", 
            "position_offered": "AI Research Intern", 
            "description": "We are a fast-paced startup building custom NLP models. Must be comfortable reading research papers and translating them into code.", 
            "required_skills": "Python, TensorFlow, PyTorch, Scikit-Learn", 
            "location_of_work": "Remote", "stipend": "₹25,000/month"
        },
        {
            "company_name": "CloudScale Solutions", "email": "jobs@cloudscale.in", 
            "position_offered": "Backend Cloud Intern", 
            "description": "Help us scale our APIs from thousands to millions of requests. We value clean code and scalable architecture.", 
            "required_skills": "Node.js, Express, MongoDB, REST APIs", 
            "location_of_work": "Pune, MH", "stipend": "₹20,000/month"
        },
        {
            "company_name": "PixelPerfect Agency", "email": "careers@pixelperfect.com", 
            "position_offered": "Frontend Web Developer", 
            "description": "We create stunning websites for global brands. If you have an eye for design and the coding chops to bring UI to life, we want you.", 
            "required_skills": "React.js, JavaScript, HTML, CSS", 
            "location_of_work": "Bangalore, KA", "stipend": "₹18,000/month"
        },
        {
            "company_name": "Visionary AI Startups", "email": "founder@visionary.ai", 
            "position_offered": "Tech Product Management Intern", 
            "description": "We need help organizing sprints and planning our AI product roadmap. No coding required, but you must understand the tech landscape.", 
            "required_skills": "Market Research, Communication, Agile/Scrum, Excel", 
            "location_of_work": "Delhi, DL (Hybrid)", "stipend": "₹12,000/month"
        },
        {
            "company_name": "SecureTech Vault", "email": "hr@securetech.com", 
            "position_offered": "Cybersecurity Analyst Intern", 
            "description": "Monitor network traffic and assist in vulnerability assessments. You will be actively looking for exploits in our client environments.", 
            "required_skills": "Networking, Wireshark, Linux, Ethical Hacking", 
            "location_of_work": "Hyderabad, TS", "stipend": "₹16,000/month"
        },
        {
            "company_name": "AppMakers Inc", "email": "jobs@appmakers.com", 
            "position_offered": "Mobile App Developer", 
            "description": "Help us build out cross-platform features for our flagship application. You will work directly with our lead mobile architect.", 
            "required_skills": "Flutter, Dart, Firebase, Mobile UI", 
            "location_of_work": "Chennai, TN", "stipend": "₹18,000/month"
        },
        {
            "company_name": "DataPoint Insights", "email": "careers@datapoint.in", 
            "position_offered": "Data Analytics Intern", 
            "description": "Transform raw company data into readable dashboards for our executive team. Strong visualization skills are an absolute must.", 
            "required_skills": "SQL, Tableau, Excel, PowerBI", 
            "location_of_work": "Kolkata, WB", "stipend": "₹14,000/month"
        },
        {
            "company_name": "Creative Canvas Studios", "email": "design@creativecanvas.com", 
            "position_offered": "UX/UI Design Intern", 
            "description": "We need a creative mind to build wireframes and user flows. You won't be coding, but you'll be designing what the coders build.", 
            "required_skills": "Figma, User Research, Wireframing, Prototyping", 
            "location_of_work": "Ahmedabad, GJ", "stipend": "₹15,000/month"
        },
        {
            "company_name": "InfraCloud Networks", "email": "cloud@infracloud.com", 
            "position_offered": "DevOps Engineering Intern", 
            "description": "Assist our infrastructure team with containerizing applications and maintaining deployment pipelines. Linux experience is required.", 
            "required_skills": "Docker, Kubernetes, Linux, AWS, CI/CD", 
            "location_of_work": "Pune, MH", "stipend": "₹22,000/month"
        }
    ]
    for internship in employers_data:
        company = {'company_name': internship.pop('company_name'), 'email': internship.pop('email')}
        internship['employer_id'] = db.employers.insert_one(company).inserted_id
    db.internships.insert_many(employers_data)

    print("Done! 1 demo student and 10 internships added.")

if __name__ == "__main__":
    seed_database()